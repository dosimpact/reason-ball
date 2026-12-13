"""Read explicitly scoped assumptions and compare two hypothetical recovery paths."""

import re

from domains.research_canvas.valuation import (
    ValuationRequest,
    recovery_projection,
    recovery_required_margin,
    value_scenario,
)

_NUM = r"[+\-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
_SCALES = {
    "": 1,
    "천": 1_000,
    "백만": 1_000_000,
    "억": 100_000_000,
    "십억": 1_000_000_000,
}
_CURRENCY = {"달러": "USD", "USD": "USD", "원": "KRW", "KRW": "KRW"}
_MONEY = (
    r"금액(?:은|이|\s*단위(?:는)?\s*[:=]?)\s*(천|백만|십억|억)?\s*(달러|USD|원|KRW)"
)
_SHARES = r"주식\s*수(?:는|가|\s*단위(?:는)?\s*[:=]?)\s*(천|백만|십억|억)?\s*주"
_IMMEDIATE = r"즉시\s*(?:회복|정상화)"
_DELAYED = r"지연(?:안|\s*회복|\s*정상화)?"
_PRIOR = r"(?:전년|직전(?:\s*비교)?\s*연도|과거\s*비교\s*연도)"


def applies(question):
    hypothetical = re.search(
        r"가상|예제|hypothetical", question, re.IGNORECASE
    ) or re.match(
        r"\s*가정\s*[:：]",
        question,
    )
    return bool(hypothetical) and all(
        re.search(term, question, re.IGNORECASE)
        for term in (_IMMEDIATE, _DELAYED, r"DCF")
    )


def _single(text, pattern, label):
    matches = re.findall(pattern, text, re.IGNORECASE)
    if not matches or len(set(matches)) != 1:
        raise ValueError(f"{label} 값을 하나로 명시해 주세요.")
    return matches[0]


def _number(value):
    return float(value.replace(",", ""))


def _margin_inputs(text, label, numerator, denominators):
    ratios = re.findall(rf"({_NUM})\s*/\s*({_NUM})", text)
    percentages = re.findall(rf"마진(?:을|은|이)?\s*({_NUM})\s*%(?!p)", text)
    options = [float(_number(value)) / 100 for value in percentages]
    for left, right in ratios:
        left, right = map(_number, (left, right))
        if left != numerator or right <= 0 or right not in denominators:
            raise ValueError(
                f"{label} 산식의 FCF·매출 기준을 명시된 값과 일치시켜 주세요."
            )
        options.append(left / right)
    if options and any(abs(value - options[0]) > 1e-8 for value in options[1:]):
        raise ValueError(f"{label} 가정의 비율과 백분율이 상충합니다.")
    return options[0] if options else None


def _parse(question):
    question = question.replace("−", "-").replace("–", "-")
    money_scale, currency_alias = _single(question, _MONEY, "금액 단위")
    shares_scale = _single(question, _SHARES, "주식 수 단위")
    currency = _CURRENCY[currency_alias.upper()]
    bare = rf"({_NUM})(?![\d,.]\d|\d|\s*(?:천|백만|십억|억|달러|USD|원|KRW|주))"

    def amount(pattern, label):
        return _number(
            _single(question, pattern + r"(?:은|이|는)?\s*[:=]?\s*" + bare, label)
        )

    revenue = amount(r"(?:최근\s*12\s*개월|TTM)\s*매출", "최근 12개월 매출")
    prior_label = _PRIOR + r"\s*FCF"
    prior = amount(prior_label, "직전 비교연도 FCF")
    prior_sales_label = _PRIOR + r"\s*매출"
    denominators = {revenue}
    if re.search(prior_sales_label, question, re.IGNORECASE):
        denominators.add(amount(prior_sales_label, "직전 비교연도 매출"))
    current_text = re.sub(
        prior_label + r"(?:은|이|는)?\s*[:=]?\s*" + bare,
        "",
        question,
        flags=re.IGNORECASE,
    )
    fcf = _number(
        _single(current_text, r"(?<![A-Z])FCF(?:는|가)?\s*[:=]?\s*" + bare, "현재 FCF")
    )
    debt = amount(r"순부채", "순부채")
    shares = amount(r"주식\s*수", "주식 수")
    price_value, price_unit = _single(
        question,
        rf"(?:기준\s*)?주가(?:는)?\s*({_NUM})\s*(달러|USD|원|KRW)",
        "기준 주가·통화",
    )
    if _CURRENCY[price_unit.upper()] != currency:
        raise ValueError("금액과 기준 주가의 통화를 일치시켜 주세요.")
    if not (
        revenue > 0 and fcf <= 0 and prior > 0 and all(d > 0 for d in denominators)
    ):
        raise ValueError(
            "이 비교에는 양수 매출, 현재 비양수 FCF 및 직전 양수 FCF가 필요합니다."
        )

    if not re.search(
        r"FCF\s*(?:를\s*FCFF\s*의?\s*대용|=\s*FCFF)", question, re.IGNORECASE
    ):
        raise ValueError("FCF를 FCFF 대용치로 쓰는지 명시해 주세요.")
    if not re.search(r"연말\s*할인", question) or re.search(
        r"(?:연초|기초|연중|중간)\s*할인", question
    ):
        raise ValueError("할인 시점은 연말 할인으로만 명시해 주세요.")
    clauses = re.search(
        rf"{_IMMEDIATE}(.*?){_DELAYED}(.*)", question, re.IGNORECASE | re.DOTALL
    )
    if (
        not clauses
        or not re.search(r"유지|고정", clauses[1])
        or not re.search(
            r"(?:목표|동일한 마진).*?(?:같은\s*%p|동일한\s*%p|선형)",
            clauses[2],
            re.DOTALL,
        )
    ):
        raise ValueError("즉시 마진 유지와 지연 선형 회복 경로를 각각 명시해 주세요.")
    if any(re.search(r"시점\s*[1-9]\d*", part) for part in (clauses[1], clauses[2])):
        raise ValueError("두 경로의 시작 시점을 0으로 명시해 주세요.")
    target = _margin_inputs(clauses[1], "즉시 회복 목표 마진", prior, denominators)
    if target is None:
        raise ValueError("목표 마진을 백분율이나 FCF/매출 산식으로 명시해 주세요.")
    # The delayed path starts from measured current FCF / sales by definition.
    # A separately stated starting margin must agree with those source inputs.
    start = fcf / revenue
    delayed_clause = re.split(r"에서|부터|목표", clauses[2], maxsplit=1)[0]
    stated_start = _margin_inputs(delayed_clause, "지연 경로 출발 마진", fcf, {revenue})
    if stated_start is not None and abs(stated_start - start) > 5e-5:
        raise ValueError("지연 출발 마진과 현재 FCF/매출이 상충합니다.")
    separate_end = re.search(rf"목표\s*마진(?:은|을)?\s*({_NUM})\s*%(?!p)", clauses[2])
    if separate_end and abs(_number(separate_end[1]) / 100 - target) > 1e-8:
        raise ValueError("두 경로의 목표 마진이 상충합니다.")

    growth = _number(
        _single(
            question, rf"매출(?:은|이)?\s*(?:매년|연)\s*({_NUM})\s*%", "연 매출 성장률"
        )
    )
    discount = _number(
        _single(question, rf"(?:WACC|할인율)(?:는|은)?\s*({_NUM})\s*%", "할인율")
    )
    terminal = _number(
        _single(question, rf"영구\s*성장률(?:은|이)?\s*({_NUM})\s*%", "영구성장률")
    )
    years = int(_single(question, r"(?<!\d)(\d{1,2})\s*년\s*간\b", "회복 기간"))
    count = _SCALES[shares_scale]
    scale = _SCALES[money_scale]
    fields = {
        "method": "fcff_recovery",
        "currency": currency,
        "years": years,
        "discount_pct": discount,
        "growth_pct": growth,
        "terminal_growth_pct": terminal,
        "revenue": revenue * scale,
        "net_debt": debt * scale,
        "shares": shares * count,
        "target_margin_pct": 100 * target,
    }
    immediate = ValuationRequest(starting_margin_pct=100 * target, **fields)
    delayed = ValuationRequest(
        starting_margin_pct=100 * start, price=_number(price_value), **fields
    )
    if re.search(r"/", clauses[1]):
        numerator, denominator = re.findall(rf"({_NUM})\s*/\s*({_NUM})", clauses[1])[0]
        target_basis = f"사용자가 명시한 FCF {numerator} / 매출 {denominator}"
    else:
        target_basis = "사용자가 명시한 목표 마진"
    return immediate, delayed, scale, money_scale, currency_alias, target_basis


def compare_recovery(question: str) -> dict:
    try:
        immediate, delayed, scale, scale_label, alias, target_basis = _parse(question)
    except ValueError as exc:
        return {"status": "invalid", "error": str(exc).split("\n", 1)[0]}
    calc = [value_scenario(args) for args in (immediate, delayed)]
    if any(item["status"] != "ready" for item in calc):
        return next(item for item in calc if item["status"] != "ready")
    models = []
    for label, args, result in zip(
        ("즉시 회복", "지연 회복"), (immediate, delayed), calc, strict=True
    ):
        models.append(
            dict(
                result,
                title=label + " · 가상 DCF",
                inputs=args.model_dump(exclude_none=True),
                source="사용자 입력 · FCF를 FCFF 대용치로 사용하는 가상 가정",
            )
        )
    assert immediate.growth_pct is not None and immediate.target_margin_pct is not None
    growth, target = immediate.growth_pct / 100, immediate.target_margin_pct / 100
    cash = recovery_projection(immediate, growth, target)
    recovery = recovery_projection(delayed, growth, target)
    unit = f"{scale_label} {alias}".strip()
    headers = [
        "시점",
        f"매출 ({unit})",
        "즉시 회복 마진 (%)",
        f"즉시 FCFF 대용치 ({unit})",
        "지연 회복 마진 (%)",
        f"지연 FCFF 대용치 ({unit})",
        "근거",
    ]
    rows = [
        [
            "시점 0 · 할인 제외" if year == 0 else f"{year}년 차",
            f"{sales / scale:,.2f}",
            f"{margin * 100:z.5f}",
            f"{flow / scale:,.2f}",
            f"{other_margin * 100:z.5f}",
            f"{other_flow / scale:,.2f}",
            [],
        ]
        for (year, sales, margin, flow), (_, _, other_margin, other_flow) in zip(
            cash, recovery, strict=True
        )
    ]
    now_value, delayed_value = [result["rows"][0]["perShare"] for result in calc]
    summary = [
        (
            f"사용자 가정에 따른 주당가치 · 즉시 회복 {now_value:.5f} {delayed.currency}/주, "
            f"지연 회복 {delayed_value:.5f} {delayed.currency}/주."
        ),
    ]
    required = recovery_required_margin(delayed)
    if required is None:
        summary.append(
            f"지연안에서 {delayed.price:g} {delayed.currency}/주를 설명할 목표 마진은 모형 범위(0% 초과~100%) 밖입니다."
        )
    else:
        summary.append(
            f"지연안에서 {delayed.price:g} {delayed.currency}/주를 설명하는 {delayed.years}년 차 FCF 마진은 {required:.5f}%입니다."
        )
    summary.append(
        f"다음 실적 점검 · 전년 동기 매출 성장률과 최신 TTM 매출 대비 (영업현금−현금 설비투자)를 확인하세요. "
        f"1년 차 매출 {cash[1][1] / scale:,.2f}{unit}, 지연안 FCF 마진 {recovery[1][2] * 100:z.5f}%가 기준입니다. "
        "운전자본 일회성 유입을 제거한 뒤에도 마진이 기준에 못 미치거나 희석이 확대되면 회복 가정을 재검토하세요."
    )
    notes = summary + [
        f"공통 목표 마진 {target * 100:z.5f}% · {target_basis}.",
        "초기 가정의 비교표입니다. 시점 0의 현금흐름은 가치에 더하지 않으며, 이후 현금흐름을 연말 할인합니다.",
        "예측 종료 후 매출은 영구성장률로 성장하고 최종 마진을 유지합니다. 순부채 차감 후 주식 수로 나눕니다.",
        "FCF는 FCFF의 대용치입니다. 이자·리스·주식보상 및 희석을 별도로 모델링하지 않았습니다.",
    ]
    return {
        "status": "ready",
        "models": models,
        "notes": notes,
        "summary": summary,
        "headers": headers,
        "rows": rows,
        "sources": [],
    }
