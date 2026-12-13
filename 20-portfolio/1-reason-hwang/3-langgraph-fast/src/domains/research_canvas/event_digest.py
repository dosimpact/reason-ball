"""Summarize already verified filing excerpts without copying their quotations."""

import re
from decimal import Decimal

_CASH = r"(?:US\$|USD\s*|\$|EUR\s*|€|GBP\s*|£|KRW\s*|₩)\s*\d[\d,]*(?:\.\d+)?\s*(?:billion|million|thousand)"
_MONEY = re.compile(
    r"(?P<currency>US\$|USD|\$|EUR|€|GBP|£|KRW|₩)\s*(?P<amount>\d[\d,]*(?:\.\d+)?)\s*"
    r"(?P<scale>billion|million|thousand)",
    re.IGNORECASE,
)
_SEGMENT = re.compile(
    rf"^[\s•]*(?:[Tt]he\s+)?(?P<segment>[A-Z][\w&' /.-]{{1,56}}?)\s+segment\s+"
    rf"(?P<metric>(?:adjusted\s+)?EBITDA|operating income|operating profit)"
    rf"(?P<loss>\s+loss(?:es)?)?\s+(?:was|were|of|increased to|decreased to|totaled)\s+(?P<value>{_CASH})",
    re.IGNORECASE,
)
_MOVE = re.compile(
    rf"\b(?P<direction>down|up|improv\w*|worsen\w*|decreased by|increased by)\s+"
    rf"(?:by\s+)?(?P<value>{_CASH})\s*(?:YoY|year.over.year|from a year earlier)",
    re.IGNORECASE,
)
_FINE = re.compile(
    rf"(?:{_CASH}\s+(?:of|for)\s+(?:certain\s+)?(?:administrative|regulatory)\s+fines?\b"
    rf"|(?:administrative|regulatory)\s+fines?\s+(?:of|totaling|of approximately)\s+{_CASH})",
    re.IGNORECASE,
)
_FIRE = re.compile(
    rf"(?:{_CASH}\s*(?:of\s+)?(?:\w+\s+){{0,4}}loss(?:es)?\b[^.;]{{0,65}}\bfire\b"
    rf"|\bfire\b[^.;]{{0,65}}\b(?:loss(?:es)?|charges?|expenses?)\b\s+(?:of\s+)?{_CASH})",
    re.IGNORECASE,
)
_DATE = re.compile(r"\b(\d{4}-\d{2}-\d{2}) 기준\b")
_OPINC = re.compile(
    rf"(?P<value>{_CASH})\s+decrease\s+(?:to|in)\s+net\s+(?:\(loss\)\s*)?income",
    re.IGNORECASE,
)


_CFO_SCOPE = re.compile(
    r"\b(?P<scope>(?:(?:trailing )?(?:three|six|nine|twelve|3|6|9|12) months|"
    r"(?:fiscal )?years?|quarters?)) ended\b",
    re.IGNORECASE,
)
_CFO_AMOUNT = re.compile(
    rf"\b(?:operating cash flow|cash from operations|cash flows? from operating activities|"
    rf"(?:net )?cash provided by operating activities)\s+(?P<direction>increased|decreased)\s+(?:by )?(?P<value>{_CASH})",
    re.IGNORECASE,
)
_CASH_TAX_PAYMENT = re.compile(
    rf"(?<!\w)(?P<value>{_CASH})\s+of cash payments for income taxes\b",
    re.IGNORECASE,
)
_CASH_DRIVERS = (
    (
        "고객 현금 회수",
        r"cash (?:received from customers|collections from (?:our )?customers)|cash received from our customers",
    ),
    (
        "현금 법인세",
        r"cash (?:tax payments|payments for income taxes)|cash used to pay income taxes",
    ),
    ("공급사 현금 지급", r"cash (?:paid|payments) to suppliers"),
    (
        "영업 지출",
        r"cash payments for cost of revenues and operating expenses|operational spending",
    ),
    ("순손익", r"net (?:\(loss\) )?income|net loss"),
    ("운전자본", r"working capital"),
    (
        "재고 매입·회수 시점",
        r"timing of inventory purchases|decrease in inventory|increase in inventory",
    ),
)


def _operating_cash_note(event: str, quote: str) -> str | None:
    drivers = [
        label
        for label, pattern in _CASH_DRIVERS
        if re.search(pattern, quote, re.IGNORECASE)
    ]
    if not drivers:
        return None
    match = _CFO_SCOPE.search(quote)
    scopes = {
        "three months": "3개월",
        "3 months": "3개월",
        "six months": "6개월",
        "6 months": "6개월",
        "nine months": "9개월 누적",
        "9 months": "9개월 누적",
        "twelve months": "12개월",
        "trailing twelve months": "최근 12개월",
        "trailing 12 months": "최근 12개월",
        "quarter": "분기",
        "fiscal year": "회계연도",
        "year": "연간",
    }
    period = scopes.get(match["scope"].lower(), "") if match else ""
    header = (
        f"영업현금 공시 설명 · {period} · "
        if period
        else "영업현금 공시 설명 · 기간 범위 원문 참조 · "
    )
    amount = _CFO_AMOUNT.search(quote)
    quantified = (
        f"{_money(amount['value'])} {'증가' if amount['direction'].lower() == 'increased' else '감소'}. "
        if amount
        else ""
    )
    # Preserve explicit directions when the verb and affected cash source are adjacent.
    detail = [
        label
        + (
            " 증가"
            if re.search(
                rf"(?:increase in|higher|more) (?:the )?(?:{pattern})",
                quote,
                re.IGNORECASE,
            )
            else " 감소"
            if re.search(
                rf"(?:decrease in|lower|less) (?:the )?(?:{pattern})",
                quote,
                re.IGNORECASE,
            )
            else ""
        )
        for label, pattern in _CASH_DRIVERS
        if label in drivers
    ]
    if net := _OPINC.search(quote):
        detail = [piece for piece in detail if not piece.startswith("순손익")]
        detail.insert(0, f"순손익 {_money(net['value'])} 감소")
    if tax := _CASH_TAX_PAYMENT.search(quote):
        detail = [piece for piece in detail if not piece.startswith("현금 법인세")]
        detail.append(
            f"현금 법인세 납부 {_money(tax['value'])}(납부액이며 전년 대비 증감액은 미제시)"
        )
    source = re.search(r"\[[^\]]+\]\(https://www\.sec\.gov/[^\s)]+\)", event)
    return (
        header
        + quantified
        + "회사가 밝힌 현금 변동 요인 · "
        + " / ".join(detail)
        + "."
        + (f" {source[0]}" if source else "")
    )


def _money(raw: str) -> str:
    match = _MONEY.search(raw)
    if not match:
        return ""
    currency = {
        "USD": "USD",
        "$": "USD",
        "US$": "USD",
        "EUR": "EUR",
        "€": "EUR",
        "GBP": "GBP",
        "£": "GBP",
        "KRW": "KRW",
        "₩": "KRW",
    }[match["currency"].upper()]
    scale = {"billion": 1000, "million": 1, "thousand": Decimal("0.001")}[
        match["scale"].lower()
    ]
    amount = format(Decimal(match["amount"].replace(",", "")) * scale, ",f")
    if "." in amount:
        amount = amount.rstrip("0").rstrip(".")
    return f"{amount}백만 {currency}"


def _segment(quote: str) -> str | None:
    match = _SEGMENT.search(quote)
    if not match:
        return None
    metric = (
        "조정 EBITDA"
        if match["metric"].lower().startswith("adjusted")
        else ("EBITDA" if match["metric"].upper() == "EBITDA" else "영업이익")
    )
    text = f"{match['segment']} 부문 {metric} "
    if match["loss"]:
        text += "손실 "
    text += _money(match["value"])
    if move := _MOVE.search(quote[match.end() :]):
        direction = move["direction"].casefold()
        label = (
            "개선"
            if direction.startswith("improv")
            else "악화"
            if direction.startswith("worsen")
            else "감소"
            if direction in {"down", "decreased by"}
            else "증가"
        )
        text += f", 전년 동기 대비 {_money(move['value'])} {label}"
    if margin := re.search(r"margin of (\d+(?:\.\d+)?)%", quote, re.IGNORECASE):
        text += (
            f", EBITDA 마진 {margin[1]}%"
            if "EBITDA" in metric
            else f", 이익률 {margin[1]}%"
        )
        if move := re.search(
            r"(down|up)\s+(\d+(?:\.\d+)?)\s+bps\s+YoY",
            quote[margin.end() :],
            re.IGNORECASE,
        ):
            change = Decimal(move[2]) / 100
            text += f" ({'−' if move[1].lower() == 'down' else '+'}{change:.2f}%p)"
    return text


def _fine(quote: str) -> tuple[str, bool] | None:
    match = _FINE.search(quote)
    if not match:
        return None
    # The payment status must be attached to this liability, not to a second event.
    context = quote[match.end() :].split(", and ", 1)[0].split(" and $", 1)[0]
    unpaid = bool(
        re.search(
            r"\b(?:remain(?:ed|s)?|wer[e]?|are|was|still)\s+unpaid\b",
            context,
            re.IGNORECASE,
        )
    )
    amount = _money(match[0])
    status = (
        "보고기간 말 현재 미지급" if unpaid else "손익 인식과 실제 납부 시점 확인 필요"
    )
    return f"행정·규제 벌금 {amount} · {status}", unpaid


def digest(events: list[str]) -> list[str]:
    """Return concise Korean evidence and the corresponding thesis checks."""
    facts: dict[str, str] = {}
    report_day = ""
    unpaid = False
    inventory_note = ""
    fallback = set()
    cash_drivers = []
    for event in events:
        quote = re.search(r"“([^”]+)”", event)
        if not quote:
            continue
        if date := _DATE.search(event):
            report_day = report_day or date[1]
        text = quote[1]
        if event.startswith("영업현금 변동 요인 ·") and (
            driver := _operating_cash_note(event, text)
        ):
            cash_drivers.append(driver)
        if piece := _segment(text):
            facts.setdefault("segment:" + piece, piece)
        if result := _fine(text):
            fine, still_due = result
            if "fine" not in facts or still_due:
                facts["fine"] = fine
            unpaid |= still_due
        if fire := _FIRE.search(text):
            amount = _money(fire[0])
            if "inventory" in fire[0].casefold():
                inventory_note = inventory_note or f"재고손실 별도 공시 {amount}"
            elif "fire" not in facts:
                facts["fire"] = f"화재 관련 손실 {amount}"
        if re.search(r"operating cash flow", text, re.IGNORECASE) and (
            net := _OPINC.search(text)
        ):
            facts.setdefault(
                "income",
                f"회사가 영업현금흐름 전년 동기 변화의 한 원인으로 순손익 {_money(net['value'])} 감소를 제시",
            )
        label = event.split(" · ", 1)[0]
        if label in {
            "보안·운영 사건",
            "규제·법적 비용",
            "구조조정·일회 조정",
            "운영·수익성 요인",
        }:
            fallback.add(label)
    points = []
    if cap := [facts[key] for key in ("fine", "fire") if key in facts]:
        if inventory_note:
            cap.append(
                inventory_note
                + (" · 중복 가능해 합산하지 않음" if "fire" in facts else "")
            )
        points.append(
            "비용·사건"
            + (f" ({report_day} 기준)" if report_day else "")
            + " · "
            + " / ".join(cap)
            + "."
        )
    elif inventory_note:
        points.append(f"화재로 인한 {inventory_note} · 실제 현금 유출은 별도 확인.")
    elif fallback:
        points.append(
            "공시 요점 · "
            + ", ".join(sorted(fallback))
            + "의 수익성 관련 언급을 확인했습니다. 비용과 실제 현금 유출의 차이는 원문에서 확인할 수 있습니다."
        )
    if cash_drivers:
        points.extend(list(dict.fromkeys(cash_drivers))[:2])
        points.append(
            "공시가 설명한 현금 변동 요인입니다. 분기·누적·최근 12개월 범위를 서로 대체하거나 사업별 투자 효과로 환산하지 않습니다."
        )
    elif income := facts.get("income"):
        points.append(income + ". 이 금액은 영업현금흐름 증감액과 구분합니다.")
    segments = [text for key, text in facts.items() if key.startswith("segment:")]
    if segments:
        points.append(
            "부문 수익성 · "
            + " / ".join(segments[:2])
            + ". 부문 이익과 전사 FCF는 구분합니다."
        )
    if not points:
        return []
    checks = []
    if unpaid:
        checks.append(
            "미지급 벌금은 납부 시기에 현금에 반영하되 같은 의무를 순부채에서 중복 차감하지 않습니다"
        )
    if "fire" in facts or inventory_note:
        checks.append("복구비와 보험금은 실제 현금 수지와 공시 범위를 확인합니다")
    if segments:
        checks.append(
            "본업 마진이 회복되고 손실 부문이 축소되면 회복 가설을 지지하며, 본업 마진 저하나 손실 확대가 지속되면 기준 가정을 재검토합니다"
        )
    elif fallback:
        checks.append(
            "사건 비용의 지급·재발 이후에도 영업현금이 설비투자를 웃도는지 확인합니다"
        )
    if checks:
        points.append("다음 실적 검증 · " + ". ".join(checks) + ".")
    return points
