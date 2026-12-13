"""Extract explicit Korean scenario values for the cash-flow quality assessment."""

import re

from pydantic import ValidationError

from domains.research_canvas.hypothesis import HypothesisInputs, assess_inputs

__all__ = ["HypothesisInputs", "assess_followup", "assess_hypothesis", "assess_inputs"]

_FIELDS = {
    "revenue": r"매출액|매출|revenue|sales",
    "ocf": r"영업활동\s*현금흐름|영업현금흐름|영업현금|OCF|CFO",
    "capex": r"(?:현금\s*)?(?:설비\s*투자(?:액|비)?|자본적\s*지출)|CapEx",
    "reported_fcf": r"(?:(?:회사가\s*발표한|공시|경영진|회사\s*발표|제시|보고)\s*)?(?:잉여현금흐름|FCF)",
    "recurring_ocf_adjustment": r"(?:영업현금(?:흐름)?에\s*)?포함된\s*(?:일회성|비반복)\s*(?:순현금|현금|유입|유출)|(?:일회성|비반복)\s*(?:순현금|현금(?:\s*(?:유입|유출))?|유입|유출)",
    "working_capital_ocf_effect": r"(?:(?:영업활동\s*현금흐름|영업현금(?:흐름)?|OCF|CFO)에\s*(?:포함된|반영된)\s*)?운전\s*자본(?:\s*변동)?\s*(?:순\s*)?(?:현금(?:\s*(?:효과|영향|유입|유출))?|현금흐름|효과|영향|기여)(?:\s*\((?:OCF|CFO|영업현금(?:흐름)?)에?\s*(?:이미\s*)?포함\))?",
    "sbc": r"주식(?:기준)?\s*보상(?:액|비용)?|SBC",
    "buyback": r"(?:자사주|자기주식)\s*(?:매입|취득)(?:액|금액|에\s*쓴\s*금액)?|buyback",
    "dividends": r"현금\s*배당(?:금|액)?|배당액",
    "net_income": r"(?:당기\s*)?순이익|net\s*income",
    "avg_assets": r"평균\s*(?:총\s*)?자산(?:총계)?|(?:총\s*)?자산\s*평균",
    "roa_pct": r"(?:총)?자산(?:수익률|이익률)|ROA",
    "equity_multiplier": r"자기\s*자본\s*승수|(?:총)?자산\s*(?:/|대비)\s*(?:평균\s*)?자기\s*자본|(?:재무\s*)?레버리지",
    "avg_equity": r"평균\s*(?:자기\s*)?자본(?:총계)?|(?:자기\s*)?자본\s*평균",
    "opening_equity": r"기초\s*(?:자기\s*)?자본(?:총계)?",
    "closing_equity": r"기말\s*(?:자기\s*)?자본(?:총계)?",
    "roe_pct": r"자기자본이익률|ROE",
    "net_debt": r"순부채|순차입금|net debt",
    "avg_shares": r"(?:(?:가중\s*)?평균)\s*(?:발행|유통)?\s*주식\s*수",
    "avg_diluted_shares": r"(?:희석\s*가중\s*평균|가중\s*평균\s*희석)\s*(?:발행)?\s*주식\s*수",
    "ending_shares": r"(?:기말|기말\s*발행|기말\s*유통)\s*주식\s*수",
    "repurchased_shares": r"(?:자사주\s*)?매입\s*(?:한\s*)?주식\s*수|자사주\s*매입량",
    "issued_shares": r"(?:신규\s*)?발행\s*(?:한\s*)?주식\s*수|(?:신주|주식)\s*발행량",
    "share_count": r"(?:유통\s*)?주식\s*수",
}
_ORDER = (
    "working_capital_ocf_effect",
    "recurring_ocf_adjustment",
    "avg_diluted_shares",
    "avg_shares",
    "ending_shares",
    "repurchased_shares",
    "issued_shares",
    *(
        key
        for key in _FIELDS
        if key
        not in {
            "working_capital_ocf_effect",
            "recurring_ocf_adjustment",
            "avg_diluted_shares",
            "avg_shares",
            "ending_shares",
            "repurchased_shares",
            "issued_shares",
        }
    ),
)
_METRIC = re.compile(
    r"(?<![A-Za-z])(?:"
    + "|".join(f"(?P<{key}>{_FIELDS[key]})" for key in _ORDER)
    + r")(?![A-Za-z])",
    re.IGNORECASE,
)
_OLD = r"전년(?:도|\s*동기)?|작년|직전(?:\s*비교)?(?:\s*연도|분기|기)?|이전\s*(?:연도|분기|기간|기)"
_NEW = r"올해|금년|최근\s*12\s*개월|당기|현재(?:\s*기간)?|최근\s*(?:연도|분기|기간|기)"
_PERIOD = re.compile(
    rf"(?P<previous>{_OLD})|(?P<latest>{_NEW})|(?P<year>(?:19|20)\d{{2}}\s*년(?:\s*[1-4]\s*분기)?)",
    re.IGNORECASE,
)
_NUMBER = r"[+\-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
_MAGNITUDE = r"조|십억|억|백만|만|천"
_CURRENCY = r"달러|미\s*달러|USD|원|KRW|유로|EUR|엔|JPY|파운드|GBP"
_UNIT = rf"(?:{_MAGNITUDE})?\s*(?:{_CURRENCY}|주|%|배)"
_VALUE = re.compile(
    rf"^\s*(?:은|는|이|가|을|를|만|도|:|=)?\s*(?P<value>{_NUMBER})(?![\d,.]\d|\d)\s*(?P<unit>{_UNIT})?",
    re.IGNORECASE,
)
_PAIR = re.compile(
    rf"^\s*(?:은|는|이|가|만|도|:|=)?\s*(?P<left>{_NUMBER})\s*(?P<left_unit>{_UNIT})?\s*(?:→|->|에서)\s*(?:(?:{_NEW})\s*)?(?P<right>{_NUMBER})(?![\d,.]\d|\d)\s*(?P<right_unit>{_UNIT})?",
    re.IGNORECASE,
)
_SCALES = {"": 1, "천": 1e3, "만": 1e4, "백만": 1e6, "억": 1e8, "십억": 1e9, "조": 1e12}
_CODES = {
    "원": "KRW",
    "KRW": "KRW",
    "달러": "USD",
    "미달러": "USD",
    "USD": "USD",
    "유로": "EUR",
    "EUR": "EUR",
    "엔": "JPY",
    "JPY": "JPY",
    "파운드": "GBP",
    "GBP": "GBP",
    "주": "shares",
    "%": "percent",
    "배": "multiple",
}
_SHARES = {
    "avg_diluted_shares",
    "ending_shares",
    "repurchased_shares",
    "issued_shares",
    "share_count",
    "avg_shares",
}
_PERCENT = {"roe_pct", "roa_pct"}
_UNITS = re.compile(rf"({_MAGNITUDE})?\s*({_CURRENCY}|주|%|배)", re.IGNORECASE)


def _unit(value):
    if not value:
        return None
    match = _UNITS.fullmatch(value.strip())
    if not match:
        return None
    return (
        _CODES[match[2].replace(" ", "").upper()],
        _SCALES[match[1] or ""],
        value.strip(),
    )


def _value(raw, unit, key, money, shares):
    resolved = (
        _unit(unit)
        if unit
        else (
            ("percent", 1, "%")
            if key in _PERCENT
            else ("multiple", 1, "배")
            if key == "equity_multiplier"
            else shares
            if key in _SHARES
            else money
        )
    )
    if not resolved:
        return None
    currency, factor, _ = resolved
    allowed = (
        {"percent"}
        if key in _PERCENT
        else {"multiple"}
        if key == "equity_multiplier"
        else {"shares"}
        if key in _SHARES
        else {"KRW", "USD", "EUR", "JPY", "GBP"}
    )
    if currency not in allowed or (currency in {"percent", "multiple"} and factor != 1):
        return None
    value = float(raw.replace(",", "")) * factor
    return value, currency, resolved


def _context(marker, years):
    if marker.lastgroup == "previous":
        return "prior"
    if marker.lastgroup == "latest":
        return "current"
    year = marker[0].replace(" ", "")
    if len(years) < 2:
        return "current"
    if year == years[0]:
        return "prior"
    return "current" if year == years[-1] else None


def _context_ahead(context, fragment, years):
    marker = _PERIOD.match(fragment.lstrip(" 은는이가:="))
    if marker:
        prior = fragment[: len(fragment) - len(fragment.lstrip(" 은는이가:="))]
        return _context(marker, years), prior + fragment.lstrip(" 은는이가:=")[
            marker.end() :
        ]
    return context, fragment


def _adjustment_is_explicit(question, position, label):
    nearby = question[max(0, position - 70) : position + 110]
    if "포함된" in label and re.search(r"영업현금|OCF|CFO", label, re.IGNORECASE):
        return True
    # Capture only a stated inclusion in OCF, never a generic one-time expense,
    # IFRS gain, investing receipt, EBITDA item, or a hypothetical exclusion.
    return bool(
        re.search(
            r"(?:영업현금(?:흐름)?|OCF|CFO)[^.;\n]{0,34}(?:포함|반영)[^.;\n]{0,34}(?:일회성|비반복)"
            r"|(?:일회성|비반복)[^.;\n]{0,44}(?:영업현금(?:흐름)?|OCF|CFO)[^.;\n]{0,20}(?:포함|반영)",
            nearby,
            re.IGNORECASE,
        )
    ) and not bool(
        re.search(
            r"(?:영업현금(?:흐름)?|OCF|CFO)[^.;\n]{0,16}(?:미포함|불포함|제외|포함되지)",
            nearby,
            re.IGNORECASE,
        )
    )


def _working_capital_is_explicit(question, start, label):
    if re.search(r"(?:포함된|반영된|포함\))", label) and re.search(
        r"영업현금|OCF|CFO", label, re.IGNORECASE
    ):
        return True
    segment = re.split(r"[.;\n]", question[:start])[-1][-140:]
    return bool(
        re.search(
            r"(?:영업활동\s*현금흐름|영업현금(?:흐름)?|OCF|CFO)[^.;\n]{0,55}"
            r"(?:포함된|포함돼|포함되어|안에|에\s*포함|에\s*반영)",
            segment,
            re.IGNORECASE,
        )
    ) and not bool(re.search(r"제외|미포함|포함하지", segment))


def _scenario_scope(question):
    hypothetical = re.search(
        r"가상|hypothetical|예제", question, re.IGNORECASE
    ) or re.match(r"\s*가정\s*[:：]", question)
    dimensions = {
        match.lastgroup
        for match in _METRIC.finditer(question)
        if match.lastgroup is not None
    }
    diverse = bool(
        dimensions
        & {
            "recurring_ocf_adjustment",
            "working_capital_ocf_effect",
            "buyback",
            "repurchased_shares",
            "ending_shares",
            "avg_diluted_shares",
            "avg_equity",
            "roe_pct",
            "avg_assets",
            "roa_pct",
            "share_count",
            "equity_multiplier",
        }
    )
    contextual = bool(
        _PERIOD.search(question)
        and re.search(r"반증|대안|가설|뒤집|품질|왜|평가|비교|지속|질을", question)
    )
    return hypothetical and len(dimensions) >= 2 and (diverse or contextual)


def _raw_inputs(
    question,
    *,
    money_default=None,
    shares_default=None,
    known_adjustment=False,
    shared_wc_definition=False,
):
    question = question.replace("−", "-").replace("–", "-")
    global_money = re.search(
        rf"(?:(?:모든\s*)?금액\s*(?:단위|은|이)|단위)\s*(?:는|:|=)?\s*({_UNIT})",
        question,
        re.IGNORECASE,
    )
    global_shares = re.search(
        rf"주식\s*수\s*(?:단위|는)\s*(?:는|:|=)?\s*((?:{_MAGNITUDE})?\s*주)", question
    )
    money_unit = _unit(global_money[1]) if global_money else money_default
    shares_unit = _unit(global_shares[1]) if global_shares else shares_default
    markers = list(_PERIOD.finditer(question))
    years = sorted({m[0].replace(" ", "") for m in markers if m.lastgroup == "year"})
    metrics = list(_METRIC.finditer(question))
    entries: list[tuple[str, str, tuple]] = []
    notes = []
    for i, metric in enumerate(metrics):
        key = metric.lastgroup
        if key is None:
            continue
        before = [m for m in markers if m.end() <= metric.start()]
        context = _context(before[-1], years) if before else "current"
        end = metrics[i + 1].start() if i + 1 < len(metrics) else len(question)
        fragment = question[metric.end() : end]
        fragment = re.sub(
            r"^\s*(?:은|는|이|가)?\s*(?:(?:\(?\s*(?:두\s*(?:회사|기업)\s*)?(?:둘\s*다|모두|공통(?:으로)?)\s*\)?\s*[:：]?)|"
            r"(?:(?:전년|작년)\s*(?:→|->)\s*(?:올해|당기|최근)\s*[:：]?))\s*",
            "",
            fragment,
            count=2,
        )
        context, fragment = _context_ahead(context, fragment, years)
        if (
            key == "recurring_ocf_adjustment"
            and not known_adjustment
            and not _adjustment_is_explicit(question, metric.start(), metric[0])
        ):
            notes.append(
                "일회성 항목이 영업현금에 포함됐는지 불명확하여 반복 현금 계산에서 제외했습니다."
            )
            continue

        if key == "working_capital_ocf_effect" and not _working_capital_is_explicit(
            question, metric.start(), metric[0]
        ):
            scoped = question[max(0, metric.start() - 50) : metric.end() + 45]
            if shared_wc_definition and not re.search(
                r"미포함|포함하지|포함되지|별도|제외한", scoped
            ):
                notes.append(
                    "같은 비교에서 운전자본 현금효과가 양쪽 OCF에 포함됐다는 공통 정의를 가정했습니다."
                )
            else:
                notes.append(
                    "운전자본 효과가 영업현금에 포함됐는지 확인되지 않아 별도로 차감하지 않았습니다."
                )
                continue

        def add(raw, unit, scope, key=key, label=metric[0]):
            if scope is None:
                return
            amount = _value(raw, unit, key, money_unit, shares_unit)
            if amount is None:
                notes.append(f"{label}의 수치 단위가 불명확하여 판단에서 제외했습니다.")
                return
            value, currency, source_unit = amount
            if key == "recurring_ocf_adjustment" and "유출" in label:
                value = -abs(value)
            entries.append((scope, key, (value, currency, source_unit)))

        pair = _PAIR.match(fragment)
        if pair:
            add(pair["left"], pair["left_unit"] or pair["right_unit"], "prior")
            add(pair["right"], pair["right_unit"] or pair["left_unit"], "current")
            continue
        first = _VALUE.match(fragment)
        if first:
            add(first["value"], first["unit"], context)
            tail = fragment[first.end() :].lstrip(" ,;\t")
            other, tail = _context_ahead(None, tail, years)
            second = _VALUE.match(tail)
            if other is not None and second:
                add(second["value"], second["unit"], other)
    return entries, notes, years, money_unit, shares_unit


def _parse_case(
    question: str, *, require_scope: bool = True, shared_wc_definition: bool = False
) -> HypothesisInputs | None:
    if require_scope and not _scenario_scope(question):
        return None
    entries, notes, years, money, shares = _raw_inputs(
        question, shared_wc_definition=shared_wc_definition
    )
    currencies = {currency for _, _, (_, currency, _) in entries} - {
        "shares",
        "percent",
        "multiple",
    }
    if len(currencies) > 1:
        return None
    if money is None:
        money = next(
            (unit for _, _, (_, curr, unit) in entries if curr in currencies), None
        )
    if shares is None:
        shares = next(
            (unit for _, _, (_, curr, unit) in entries if curr == "shares"), None
        )
    periods: dict[str, dict] = {"prior": {}, "current": {}}
    conflicts: set[tuple[str, str]] = set()
    for period, key, (value, curr, _) in entries:
        target = periods[period]
        scale = (
            shares[1]
            if curr == "shares" and shares
            else money[1]
            if curr in currencies and money
            else 1
        )
        normalized = value / scale
        if key in target and target[key] != normalized:
            conflicts.add((period, key))
        target[key] = normalized
    for period, key in conflicts:
        periods[period].pop(key, None)
        notes.append(f"같은 기간에 서로 다른 {key} 수치가 있어 사용하지 않았습니다.")
    if not periods["current"]:
        return None
    basis = "unspecified"
    if len(years) == 2:
        # Two named years, or the same quarter of two named years.
        q1, q2 = [re.search(r"([1-4])분기", y) for y in years]
        same_quarter = q1 is not None and q2 is not None and q1[1] == q2[1]
        if same_quarter or q1 is None and q2 is None:
            basis = "comparable"
        elif bool(q1) != bool(q2):
            basis = "mismatch"

        periods["prior"]["label"], periods["current"]["label"] = years
    elif len(years) == 1:
        periods["current"]["label"] = years[0]
    elif re.search(
        r"같은\s*(?:길이|회계\s*범위|기간)|동일한\s*(?:길이|회계\s*범위|기간)", question
    ):
        basis = "comparable"
    try:
        return HypothesisInputs.model_validate(
            {
                **periods,
                "currency": next(iter(currencies), None),
                "amount_unit": money[2] if money else "공통 금액 단위",
                "shares_unit": shares[2] if shares else "주",
                "amount_scale": money[1] if money else None,
                "shares_scale": shares[1] if shares else None,
                "comparison_basis": basis,
                "source_notes": list(dict.fromkeys(notes))[:10],
            }
        )
    except ValidationError:
        return None


def assess_hypothesis(question: str) -> dict | None:
    if case := _parse_case(question):
        return assess_inputs(case, question)
    return None


_CHANGE = re.compile(
    r"바꾸|바꿔|변경|수정|정정|대신|교체|조정|다시|이라면|라면|이번에는"
)


def assess_followup(previous: str, question: str) -> dict | None:
    """Apply only latest-period explicit replacements to a recoverable user scenario."""
    case = _parse_case(previous)
    if case is None or not _CHANGE.search(question):
        return None
    if re.search(r"다음\s*(?:분기|연도|해|기)[^.;\n]{0,20}(?:은|에는|기준)", question):
        return None
    money, shares = _unit(case.amount_unit), _unit(case.shares_unit)
    shared = bool(re.search(r"같은\s*단위|단위(?:는)?\s*그대로|이전\s*단위", question))
    has_global_amount = re.search(r"금액\s*(?:단위|은|이)", previous) is not None
    has_global_shares = re.search(r"주식\s*수\s*단위", previous) is not None
    entries, notes, years, _, _ = _raw_inputs(
        question,
        money_default=money if shared or has_global_amount else None,
        shares_default=shares if shared or has_global_shares else None,
        known_adjustment=case.current.recurring_ocf_adjustment is not None,
    )
    if years and any(year != case.current.label for year in years):
        return None
    if notes or not entries:
        return None
    updates, from_values = {}, {}
    for period, key, (value, currency, _) in entries:
        if currency not in {"shares", "percent", "multiple", case.currency}:
            return None
        scale = (
            shares[1]
            if currency == "shares" and shares
            else money[1]
            if currency == case.currency and money
            else 1
        )
        target = from_values if period == "prior" else updates
        normalized = value / scale
        if key in target and target[key] != normalized:
            return None
        target[key] = normalized
    if not updates or any(
        key not in updates or value != getattr(case.current, key)
        for key, value in from_values.items()
    ):
        # A prior-context edit and a before-value mismatch both require clarification.
        return None
    if from_values and not re.search(r"→|->|에서", question):
        return None
    only = {
        match.lastgroup
        for match in _METRIC.finditer(question)
        if question[match.end() :].lstrip().startswith("만")
    }
    if only and any(
        key not in only and value != getattr(case.current, key)
        for key, value in updates.items()
    ):
        return None
    try:
        revised = HypothesisInputs.model_validate(
            {
                **case.model_dump(),
                "current": {**case.current.model_dump(), **updates},
            }
        )
    except ValidationError:
        return None
    report = assess_inputs(revised, previous + " " + question)
    update_note = "후속 계산은 최근 기간에 명시한 수치만 교체했습니다. 비교 기간과 적용 단위는 앞서 명시한 기준을 유지합니다."
    report["notes"].insert(0, update_note)
    report["summary"].insert(0, update_note)
    return report
