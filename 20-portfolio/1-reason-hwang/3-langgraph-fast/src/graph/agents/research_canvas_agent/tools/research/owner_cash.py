"""Valuation of an explicitly stated hypothetical recurring cash flow."""

import math
import re

from domains.research_canvas.valuation import ValuationRequest, value_scenario

from .perpetuity import recurrence_bridge, sbc_hypotheses

_LABELS = {
    "ocf": "공시 영업현금",
    "capex": "현금 설비투자",
    "reported": "경영진 조정 FCF",
    "sbc": "주식보상",
    "sales": "동일 기간 매출",
    "market_equity": "시가총액",
    "one_off": "영업현금 포함 일회성 순유입",
    "debt": "순부채",
    "shares": "주식 수",
    "price": "현재 주가",
    "discount": "할인율",
    "growth": "영구성장률",
}
_FIELDS = {
    "one_off": r"(?:일회성|비반복|일시(?:적(?:인)?)?)\s*(?:(?:매입채무|외상매입금|운전자본|매출채권|재고자산)\s*(?:증가|감소)?\s*(?:현금\s*)?(?:유입|유출)|순?현금\s*(?:유입|유출|흐름)?|유입|유출|현금항목)(?:액|금액)?",
    "reported": r"(?:(?:경영진|회사가?\s*(?:발표한|제시한)?|제시된?|발표|공시)\s*(?:이|은|의|이\s*제시한)?\s*)?(?:조정\s*(?:연간\s*)?)(?:FCF|잉여현금흐름)|경영진(?:은|이|의)?\s*(?:제시\s*(?:한)?\s*)?(?:FCF|잉여현금흐름)",
    "ocf": r"(?:공시\s*|보고\s*|연간\s*)?(?:영업(?:활동)?\s*현금(?:\s*흐름)?|OCF|CFO)",
    "capex": r"(?:현금\s*)?(?:설비\s*투자(?:액|비)?|자본적\s*지출)|CAPEX",
    "sbc": r"(?:주식(?:기준)?\s*보상(?:비용|액)?|SBC)",
    "sales": r"(?:동일\s*기간\s*|연간\s*|TTM\s*)?매출(?:액)?|revenue",
    "market_equity": r"시가총액|시총|주주가치\s*시가",
    "debt": r"순\s*부채|순\s*차입금|순\s*현금",
    "shares": r"(?:발행(?:유통)?\s*|보통주\s*|발행\s*보통주\s*|기말\s*|유통\s*)?주식\s*수|발행\s*주식(?=\s|\d)|희석\s*(?:가중\s*평균\s*)?(?:주식\s*수|주수)|share count",
    "price": r"현재\s*(?:거래\s*)?(?:주가|가격|가)|시장\s*가격|기준\s*주가|주가",
    "discount": r"WACC|할인율|요구수익률",
    "growth": r"영구\s*(?:FCF\s*)?성장률|장기\s*영구\s*성장률|terminal growth(?: rate)?|g(?=\s*(?:[:=]|[+-]?\d))",
}
_FIELD = re.compile(
    r"(?<![A-Za-z])(?:"
    + "|".join(f"(?P<{name}>{pattern})" for name, pattern in _FIELDS.items())
    + r")(?![A-Za-z])",
    re.IGNORECASE,
)
_LOCAL = re.compile(
    r"^\s*가정\s*[:：]|가상|hypothetical|예제|외부.{0,8}(?:없이|금지)|(?:제공된|주어진|아래)\s*(?:가정|수치|숫자|자료|정보|데이터)만",
    re.IGNORECASE,
)
_CHANGE = re.compile(
    r"바꾸|바꿔|변경|수정|정정|대신|교체|조정|다시|이라면|라면|이번에는|재계산|재평가|갱신"
)
_WORD_SCALE = {
    "": 1,
    "천": 10**3,
    "만": 10**4,
    "백만": 10**6,
    "억": 10**8,
    "십억": 10**9,
    "천만": 10**7,
    "백억": 10**10,
    "천억": 10**11,
    "조": 10**12,
    "k": 10**3,
    "m": 10**6,
    "mn": 10**6,
    "bn": 10**9,
    "thousand": 10**3,
    "million": 10**6,
    "billion": 10**9,
}
_SCALE = r"천만|천억|백억|천|백만|만|십억|억|조|thousand|million|billion|mn|bn|k|m(?![A-Za-z])"
_CURRENCY = r"USD|KRW|US\$|\$|미\s*달러|달러|원"
_DIGITS = r"[+\-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
_TRAILER = r"주|shares?|%(?!p)|" + _CURRENCY
_TOKEN = re.compile(
    rf"^\s*(?P<prefix>{_CURRENCY})?\s*(?P<value>{_DIGITS})(?![\d,.]\d|\d)"
    rf"\s*(?P<scale>{_SCALE})?\s*(?P<unit>{_TRAILER})?(?![A-Za-z])",
    re.IGNORECASE,
)
_LEAD = re.compile(r"^\s*(?:(?:의\s*가정|가정|은|는|이|가|을|를|만|도|[:=：])\s*){0,3}")
_ARROW = re.compile(r"^\s*(?:→|->|에서)\s*")
_MONEY_DECL = re.compile(
    rf"금액\s*(?:단위(?:는)?|은|이)\s*[:=：]?\s*(?P<scale>{_SCALE})?\s*(?P<currency>{_CURRENCY})",
    re.IGNORECASE,
)
_SHARES_DECL = re.compile(
    rf"주식\s*수\s*단위(?:는)?\s*[:=：]?\s*(?P<scale>{_SCALE})?\s*(?:주|shares?)",
    re.IGNORECASE,
)
_IN_OCF = re.compile(
    r"(?:영업(?:활동)?\s*현금(?:\s*흐름)?|\bOCF\b|\bCFO\b)[^.;\n]{0,35}(?:포함|반영|들어\s*있|섞여|중\s*)"
    r"[^.;\n]{0,45}(?:일회성|비반복|일시(?:적(?:인)?)?)"
    r"|(?:영업(?:활동)?\s*현금(?:\s*흐름)?|\bOCF\b|\bCFO\b)[^.;\n]{0,35}(?:에는|엔|에)"
    r"[^.;\n]{0,12}(?:일회성|비반복|일시(?:적(?:인)?)?)[^.;\n]{0,45}(?:포함|반영|들어\s*있)"
    r"|(?:일회성|비반복|일시(?:적(?:인)?)?)[^.;\n]{0,60}(?:영업(?:활동)?\s*현금(?:\s*흐름)?|\bOCF\b|\bCFO\b)[^.;\n]{0,30}(?:포함|반영|들어\s*있|섞여)",
    re.IGNORECASE,
)
_NOT_INCLUDED = re.compile(r"미포함|불포함|포함되지|영업현금.{0,10}제외", re.IGNORECASE)


def _currency(value):
    if not value:
        return None
    unit = value.upper().replace(" ", "")
    return (
        "USD"
        if unit in {"USD", "US$", "$", "달러", "미달러"}
        else "KRW"
        if unit in {"KRW", "원"}
        else None
    )


def _scope(question):
    fields = {match.lastgroup for match in _FIELD.finditer(question)}
    return bool(
        _LOCAL.search(question)
        and {"ocf", "capex"} <= fields
        and (
            {"one_off"} <= fields
            and (
                fields & {"reported", "sbc"}
                or {"discount", "debt", "shares", "price"} <= fields
                and re.search("영구|영속", question)
            )
            or {"reported", "sbc"} <= fields
            and fields & {"price", "market_equity"}
        )
        and (
            fields & {"discount", "growth", "price", "market_equity"}
            or re.search(r"적정가|저평가|고평가|주당\s*가치|요구\s*반복", question)
        )
    )


def _defaults(question, previous):
    declarations = {
        (_currency(m["currency"]), _WORD_SCALE[(m["scale"] or "").lower()])
        for m in _MONEY_DECL.finditer(question)
    }
    counts = {
        _WORD_SCALE[(m["scale"] or "").lower()] for m in _SHARES_DECL.finditer(question)
    }
    if len(declarations) > 1 or len(counts) > 1:
        raise ValueError("금액 또는 주식 수의 공통 단위가 서로 다릅니다.")
    currency, money_scale = next(iter(declarations), (None, None))
    if previous and currency and currency != previous.get("currency"):
        raise ValueError("이전 계산의 통화와 새로 명시한 통화가 다릅니다.")
    return (
        currency or (previous or {}).get("currency"),
        money_scale if money_scale is not None else (previous or {}).get("moneyScale"),
        next(iter(counts), (previous or {}).get("sharesScale")),
    )


def _resolve(token, key, currency, money_scale, shares_scale, *, paired=None):
    unit = token["unit"]
    prefix = _currency(token["prefix"])
    suffix = _currency(unit)
    if prefix and suffix and prefix != suffix:
        raise ValueError(f"{_LABELS[key]} 통화가 서로 다릅니다.")
    number = float(token["value"].replace(",", ""))
    explicit_scale = _WORD_SCALE[token["scale"].lower()] if token["scale"] else None
    if key in {"discount", "growth"}:
        if unit not in (None, "%") or prefix or explicit_scale:
            raise ValueError(f"{_LABELS[key]}는 %로 입력해 주세요.")
        return number, None
    if key == "shares":
        if prefix or (
            unit is not None and not re.fullmatch(r"주|shares?", unit, re.IGNORECASE)
        ):
            raise ValueError("주식 수 단위는 주로 입력해 주세요.")
        factor = explicit_scale or (1 if unit else shares_scale)
        if paired and factor is None:
            factor = (
                1
                if paired["unit"]
                else _WORD_SCALE.get((paired["scale"] or "").lower(), shares_scale)
            )
        if factor is None:
            raise ValueError("주식 수 단위를 명시해 주세요.")
        return number * factor, None
    if unit is not None and suffix is None:
        raise ValueError(f"{_LABELS[key]} 통화 단위가 필요합니다.")
    actual_currency = prefix or suffix
    pair_currency = _currency(paired["unit"] or paired["prefix"]) if paired else None
    resolved = actual_currency or pair_currency or currency
    if resolved is None:
        raise ValueError(f"{_LABELS[key]} 통화가 불명확합니다.")
    if key == "price":
        return number * (explicit_scale or 1), resolved
    factor = explicit_scale or (1 if actual_currency else money_scale)
    if (
        not actual_currency
        and not explicit_scale
        and paired is not None
        and pair_currency
    ):
        factor = _WORD_SCALE.get((paired["scale"] or "").lower(), 1)
    if factor is None:
        raise ValueError(f"{_LABELS[key]} 금액 단위가 불명확합니다.")
    return number * factor, resolved


def _sign(key, label, value):
    if key == "debt" and label.replace(" ", "").startswith("순현금"):
        return -value
    if key == "one_off" and "유출" in label:
        return -abs(value)
    return value


def _parse(question, previous=None):
    question = question.replace("−", "-").replace("–", "-")
    if re.search("영구|영속", question) and not re.search(
        r"(?:매출|이익|배당)\s*성장률|\d+\s*년간", question
    ):
        question = re.sub(r"(?<!영구)(?<!영구 )성장률", "영구성장률", question)
    currency, money_scale, shares_scale = _defaults(question, previous)
    values = dict((previous or {}).get("values", {}))
    old_values = dict(values)
    updates = {}
    currencies = {currency} if currency else set()
    fields = list(_FIELD.finditer(question))
    for index, mark in enumerate(fields):
        key = mark.lastgroup
        if key is None:
            continue
        end = fields[index + 1].start() if index + 1 < len(fields) else len(question)
        fragment = _LEAD.sub("", question[mark.end() : end], count=1)
        first = _TOKEN.match(fragment)
        if not first:
            continue
        tail = fragment[first.end() :]
        arrow = _ARROW.match(tail)
        last = _TOKEN.match(tail[arrow.end() :]) if arrow else None
        if arrow and not last:
            raise ValueError(f"{_LABELS[key]}의 변경 전후 값을 구분해 주세요.")
        if last:
            if previous is None:
                raise ValueError(
                    f"{_LABELS[key]} 변경 전후 값은 앞선 가정에 연결해 주세요."
                )
            before, old_unit = _resolve(
                first, key, currency, money_scale, shares_scale, paired=last
            )
            if old_unit:
                currencies.add(old_unit)
            if _sign(key, mark[0], before) != old_values.get(key):
                raise ValueError(
                    f"{_LABELS[key]} 변경 전 값이 앞서 사용한 가정과 다릅니다."
                )
        value, unit = _resolve(
            last if last else first,
            key,
            currency,
            money_scale,
            shares_scale,
            paired=first if last else None,
        )
        if unit:
            currencies.add(unit)
        value = _sign(key, mark[0], value)
        if not math.isfinite(value) or abs(value) > 10**18:
            raise ValueError(f"{_LABELS[key]} 수치 범위를 확인해 주세요.")
        if key in updates and updates[key] != value:
            raise ValueError(f"{_LABELS[key]} 수치가 서로 다릅니다.")
        updates[key] = value
    if len(currencies) > 1:
        raise ValueError("USD와 KRW를 혼합했습니다. 일관된 통화로 입력해 주세요.")
    values.update(updates)
    if previous and not updates:
        raise ValueError("변경할 항목과 대체 수치를 명시해 주세요.")
    if previous and re.search(
        r"(?:다음|내년|차기)\s*(?:분기|연도|해).{0,12}(?:기준|에는)", question
    ):
        raise ValueError("새로운 기간 가정은 별도로 입력해 주세요.")
    one_off_confirmed = bool(
        (previous or {}).get("oneOffInOcf")
        or (_IN_OCF.search(question) and not _NOT_INCLUDED.search(question))
    )
    if _NOT_INCLUDED.search(question) and "one_off" in updates:
        one_off_confirmed = False
    return {
        "values": values,
        "currency": next(iter(currencies), None),
        "moneyScale": money_scale,
        "sharesScale": shares_scale,
        "oneOffInOcf": one_off_confirmed,
    }, updates


def _amount(number, currency):
    return f"{number:z,.2f} {currency}"


def _datum(key, number, currency):
    if key in {"discount", "growth"}:
        return f"{number:g}%"
    if key == "shares":
        return f"{number:,.0f} 주"
    if key == "price":
        return f"{number:,.2f} {currency}/주"
    return _amount(number, currency)


def _comparison(value, price):
    if math.isclose(value, price, abs_tol=0.00005, rel_tol=1e-9):
        return "가정상 현재가와 유사"
    return "가정상 현재가 미달" if value < price else "가정상 현재가 상회"


def _render(state, updates, previous):
    values, currency = state["values"], state["currency"]
    report = {
        "headers": ["항목", "값·단위", "근거"],
        "rows": [],
        "notes": [],
        "summary": [],
        "models": [],
        "sources": [],
        "ownerCashInputs": state,
        "status": "partial",
    }
    notes, summary, table = report["notes"], report["summary"], report["rows"]

    def rows(label, value):
        table.append([label, value, []])

    for key, label in _LABELS.items():
        if key in values:
            if key == "one_off" and not state["oneOffInOcf"]:
                label = "일회성 현금 · 영업현금 포함 여부 미확인"
            rows(label, _datum(key, values[key], currency))
    if previous:
        changed = [key for key in updates if values[key] != previous["values"].get(key)]
        transition = " · ".join(
            f"{_LABELS[key]} "
            + (
                _datum(key, previous["values"][key], currency)
                if key in previous["values"]
                else "미입력"
            )
            + f" → {_datum(key, values[key], currency)}"
            for key in changed
        )
        retained = ", ".join(_LABELS[key] for key in values if key not in changed)
        notes.append(
            f"명시한 가정 수정 · {transition or '수치 변경 없음'}. 유지한 항목 · {retained}."
        )
    notes.append(
        "모든 수치는 여기서 제공한 가정입니다. 매출 증가에 필요한 재투자와 실제 향후 현금 유입은 검증되지 않았습니다."
    )
    if not currency or not {"ocf", "capex"} <= values.keys():
        notes.insert(0, "비교 가능한 통화·영업현금·현금 설비투자가 필요합니다.")
        summary.append(notes[0])
        return report
    if values["capex"] < 0 or values.get("sbc", 0) < 0:
        raise ValueError(
            "현금 설비투자와 주식보상은 양의 비용 또는 0으로 입력해 주세요."
        )
    if values.get("shares", 1) <= 0 or values.get("price", 1) <= 0:
        raise ValueError("주식 수와 현재 주가는 양수여야 합니다.")
    standard = values["ocf"] - values["capex"]
    rows("표준 FCF = 영업현금 − 현금 설비투자", _amount(standard, currency))
    if "reported" in values:
        gap = values["reported"] - standard
        rows("경영진 조정 FCF − 표준 FCF", _amount(gap, currency))
        if standard > 0:
            rows("표준 FCF 대비 조정률", f"{100 * gap / standard:+z.2f}%")
        notes.append(
            "경영진 조정 FCF와 표준 FCF의 차이만으로 포함 항목을 확정할 수 없습니다. "
            "지급이 끝난 일회성 비용이었다면 실제 지급액과 향후 반복 여부를 공시에서 확인합니다. "
            "정상적으로 반복되는 지출이면 표준 FCF에 유지합니다. 증설 투자라면 유지보수와 성장 투자 구분, "
            "향후 매출과 현금 회수 근거를 확인해야 합니다. 성장에 필요한 투자를 모두 제외한 영구화는 근거가 부족합니다."
        )
        conclusion, paths, thresholds = recurrence_bridge(
            values["ocf"], values["capex"], values["reported"], " " + currency
        )
        for label, amount in thresholds.items():
            rows(label, _amount(amount, currency))
        notes[:0] = [conclusion, paths]
        notes.append(sbc_hypotheses(gap, values.get("sbc"), " " + currency))
        if "sbc" in values:
            rows(
                "차이에서 SBC 전액을 뺀 잔차 · 설명 가정",
                _amount(gap - values["sbc"], currency),
            )
            rows("SBC 비용 차감 가설의 잔차", _amount(gap + values["sbc"], currency))
        summary.append(conclusion + " " + paths)
    if values.get("sales", 0) > 0:
        if "reported" in values:
            summary.append(
                f"같은 매출 기준 표준 FCF 마진 {100 * standard / values['sales']:.2f}%, 조정 마진 {100 * values['reported'] / values['sales']:.2f}%입니다."
            )
        rows("표준 FCF / 동일 기간 매출", f"{100 * standard / values['sales']:z.2f}%")
        if "reported" in values:
            rows(
                "경영진 조정 FCF / 동일 기간 매출",
                f"{100 * values['reported'] / values['sales']:z.2f}%",
            )
    elif "reported" in values:
        notes.append(
            "동일 기간 양의 매출을 확인할 때까지 조정 FCF 마진을 계산하지 않습니다."
        )
    recurring = None
    if "one_off" in values and state["oneOffInOcf"]:
        operating = values["ocf"] - values["one_off"]
        rows("반복 영업현금 = 영업현금 − 일회성 순유입", _amount(operating, currency))
        recurring = operating - values["capex"]
        rows("반복 FCF = 반복 영업현금 − 현금 설비투자", _amount(recurring, currency))
    elif "one_off" in values:
        notes.append(
            "일회성 현금이 영업현금에 포함됐는지 확인해 주세요. 반복 FCF를 추정하지 않았습니다."
        )
    else:
        notes.append(
            "반복성이 검증되지 않아 표준 FCF를 유지하는 가정과 경영진 조정액 전체가 지속되는 가정을 따로 비교합니다."
        )

    if recurring is not None:
        summary.append(
            f"표준 FCF {_amount(standard, currency)}, 일회성을 제외한 반복 FCF {_amount(recurring, currency)}입니다."
        )
        if "sbc" in values:
            rows(
                "반복 FCF − SBC · 경제적 비용 대안",
                _amount(recurring - values["sbc"], currency),
            )
            notes.append(
                "SBC 비용 대안은 주식 수를 고정합니다. 같은 보상에 대한 추가 희석을 별도로 중복 반영하지 않습니다."
            )
    required = {"discount", "growth", "debt"}
    missing = required - values.keys()
    if not ("market_equity" in values or {"price", "shares"} <= values.keys()):
        missing |= {"price", "shares"} - values.keys()
    if missing:
        unavailable = ", ".join(_LABELS[key] for key in _LABELS if key in missing)
        notes.append(f"가치·필요 반복 현금 계산 보류 · {unavailable} 미입력.")
        summary.append(notes[-1])
        return report
    discount, growth = values["discount"], values["growth"]
    if not (
        -99 <= growth < discount <= 100 and discount > 0 and discount - growth >= 1e-8
    ):
        notes.append(
            "영구가치 계산 보류 · 할인율은 양수여야 하고 영구성장률보다 높아야 합니다."
        )
        summary.append(notes[-1])
        return report
    factor = (100 + growth) / (discount - growth)
    shares, price = values.get("shares"), values.get("price")
    equity = values.get("market_equity")
    if shares and price:
        calculated = price * shares
        if equity is not None and not math.isclose(
            calculated, equity, rel_tol=1e-7, abs_tol=0.01
        ):
            raise ValueError("시가총액이 명시한 주가 × 주식 수와 일치하지 않습니다.")
        equity = calculated
    if equity is None or equity <= 0:
        raise ValueError("양의 시가총액을 확인해 주세요.")
    compare_price = price or (equity / shares if shares else None)
    market_ev = equity + values["debt"]
    if not math.isfinite(factor) or market_ev <= 0:
        notes.append(
            "시장 내재 기업가치가 비양수이거나 할인 가정이 불안정하여 필요 반복 현금을 산출하지 않습니다."
        )
        summary.append(notes[-1])
        return report
    hurdle = market_ev / factor
    rows("시장 기업가치 = 시가총액 + 순부채", _amount(market_ev, currency))
    if compare_price is not None:
        rows("비교할 현재 주가", _datum("price", compare_price, currency))
    rows("현재가 정당화에 필요한 현재 연간 반복 FCFF", _amount(hurdle, currency))
    cases = [
        ("표준 FCF를 반복한다고 가정", standard),
        ("경영진 조정 FCF가 전액 반복된다고 가정", values.get("reported")),
        ("반복 FCF 기준", recurring),
        (
            "반복 FCF에서 SBC 경제적 비용을 차감한 대안",
            recurring - values["sbc"]
            if recurring is not None and "sbc" in values
            else None,
        ),
    ]
    for label, amount in cases:
        if amount is None or amount <= 0:
            if amount is not None:
                notes.append(
                    f"{label} · 연간 흐름이 비양수여서 양의 반복 현금 영구가치를 산출하지 않습니다."
                )
            continue
        ev = amount * factor
        value_equity = ev - values["debt"]
        if label in {
            "표준 FCF를 반복한다고 가정",
            "경영진 조정 FCF가 전액 반복된다고 가정",
        }:
            rows(label + " 주주가치", _amount(value_equity, currency))
        if shares is None or compare_price is None:
            continue
        value = value_equity / shares
        comparison = _comparison(value, compare_price)
        if label.startswith(("표준", "경영진")):
            summary.append(
                f"{label} · 주당 {value:,.2f} {currency}, 현재가 {compare_price:,.2f} 대비 {comparison}."
            )
        rows(label + " 주당 가치", f"{value:,.2f} {currency}/주 · {comparison}")
        primary_case = label == "반복 FCF 기준"
        if primary_case:
            summary.insert(
                0,
                f"반복 FCF 가정의 주당 가치 {value:,.2f} {currency}, 현재가 {compare_price:,.2f} {currency} 대비 {comparison}입니다.",
            )
        if primary_case or (
            recurring is None and label == "표준 FCF를 반복한다고 가정"
        ):
            try:
                args = ValuationRequest(
                    method="fcff_dcf",
                    years=1,
                    currency=currency,
                    fcff=amount,
                    discount_pct=discount,
                    terminal_growth_pct=growth,
                    growth_pct=growth,
                    net_debt=values["debt"],
                    shares=shares,
                    price=compare_price,
                )
            except ValueError:
                notes.append(
                    "수치 범위가 편집 계산기의 입력 한도를 넘어 위 표에만 계산값을 표시했습니다."
                )
                continue
            model = value_scenario(args)
            if model["status"] == "ready":
                report["models"].append(
                    {
                        **model,
                        "title": "반복 현금 영구가치"
                        if primary_case
                        else "표준 FCF 반복 가정",
                        "source": "사용자 가정 · FCF를 FCFF 대용치로 둔 계산",
                        "inputs": args.model_dump(exclude_none=True),
                    }
                )
    summary.append(
        f"현재가를 뒷받침하는 데 필요한 연간 반복 FCFF는 {_amount(hurdle, currency)}입니다."
    )
    if recurring is not None:
        additional = hurdle - recurring
        rows(
            "필요 추가 반복 FCF · 현재 반복 FCF 대비",
            _amount(max(0, additional), currency),
        )
        rows(
            "같은 설비투자에서 필요한 반복 영업현금",
            _amount(hurdle + values["capex"], currency),
        )
        summary.append(
            f"현재 가정 대비 필요한 추가 반복 FCF는 {_amount(max(0, additional), currency)}입니다."
            if additional > 0
            else f"반복 FCF가 그 기준을 {_amount(-additional, currency)}만큼 충족합니다."
        )
        if shares and compare_price and recurring > 0:
            fair = (recurring * factor - values["debt"]) / shares

            def display(x):
                if currency == "KRW" and state.get("moneyScale") == 10**8:
                    return f"{x / 10**8:,.2f}억원"
                return _amount(x, currency)

            direction = _comparison(fair, compare_price)
            decision = [
                f"순부채 {display(values['debt'])} 반영 시 일회성 제외 적정 주가는 {fair:,.2f} {currency}입니다.",
                f"시세 {compare_price:,.2f} {currency}의 연간 현금 기준은 {display(hurdle)}입니다. 반복 현금 {display(recurring)} 대비 추가 필요액은 {display(max(0, additional))}입니다.",
                f"{direction} · "
                + (
                    "저평가 가설을 지지합니다."
                    if direction.endswith("상회")
                    else "저평가 근거가 없습니다."
                )
                + " 다음 실적에서 같은 투자 후 지속 가능한 연간 현금이 가격 기준을 넘는지 확인하세요.",
            ]
            report["decision"] = decision
            notes.extend(decision)
        report["status"] = "ready"
    else:
        shortage = max(0, hurdle - standard)
        rows("표준 FCF 대비 추가 확인 필요 반복액", _amount(shortage, currency))
        rows(
            "같은 설비투자에서 필요한 반복 영업현금",
            _amount(hurdle + values["capex"], currency),
        )
        adjusted = values.get("reported")
        if adjusted is not None and adjusted > standard and shortage > 0:
            share = 100 * shortage / (adjusted - standard)
            minimum = (
                f"판단이 바뀌려면 조정액 중 {_amount(shortage, currency)} 이상 "
                f"({share:.2f}%)이 같은 설비투자 범위에서 해마다 반복된다는 근거가 필요합니다."
                if share <= 100
                else "경영진 조정액 전부가 반복돼도 현재가의 필요액에 미치지 못합니다."
            )
        elif shortage > 0:
            minimum = f"판단을 바꾸려면 표준 대비 추가 반복 현금 {_amount(shortage, currency)}의 근거가 필요합니다."
        else:
            minimum = "표준 FCF가 그대로 반복된다면 현재가 기준을 충족합니다. 반복성을 훼손할 지출을 확인해야 합니다."
        summary.append(minimum)
        notes.append(minimum)
        if standard > 0:
            threshold = (
                "현재 가격 수준을 뒷받침"
                if standard >= hurdle
                else "현재 가격 수준에 미달"
            )
            highlights = f"표준 FCF를 반복한다고 가정하면 {threshold}합니다."
            if adjusted is not None:
                adj_result = "충족" if adjusted >= hurdle else "미달"
                highlights += (
                    f" 경영진 조정 FCF 전액 반복 가정의 결과는 {adj_result}입니다."
                )
            summary.insert(0, highlights)
        if shares is None:
            summary.append(
                "주식 수가 없어 주당 비교는 보류하고 시가총액 기준으로 비교했습니다."
            )
    notes.append(
        "가치 기준 · 현재 연간 FCF를 FCFF 대용치로 놓고 다음 해에 영구성장률을 적용했습니다. "
        "영구기업가치에서 순부채를 빼고 주식 수로 나눴습니다. 현재가 판정은 같은 설비투자와 자본구조 가정에서만 유효합니다."
    )
    notes.append(
        "판정 전환 기준 · 다음 공시에서 일회성 효과를 제거한 반복 FCFF가 위 필요액을 넘는지 확인합니다."
    )
    return report


def assess_owner_cash(question: str, previous: str | dict | None = None) -> dict | None:
    """Assess the hypothetical owner cash-flow bridge and explicit later revisions."""
    try:
        prior = None
        if previous is not None:
            if not _CHANGE.search(question) or not _FIELD.search(question):
                return None
            if isinstance(previous, str):
                if not _scope(previous):
                    return None
                prior, _ = _parse(previous)
            else:
                prior = previous.get("ownerCashInputs", previous)
                if not isinstance(prior.get("values"), dict):
                    return None
        elif not _scope(question):
            return None
        state, updates = _parse(question, prior)
        report = _render(state, updates, prior)
        if prior and report.get("status") == "ready":
            report["ownerRevision"] = True
        if re.search(r"(?:세|3)\s*(?:줄|문장)", question):
            report["brief"] = report.get("decision")
        return report
    except ValueError as error:
        return {"status": "invalid", "error": f"가정 계산 보류 · {error}"}
