"""Read bounded, period-matched SEC evidence for events affecting cash and profitability."""

import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from urllib.parse import urlsplit

import lxml.etree as etree  # noqa: PLR0402 - explicit module import for the type checker
from lxml import html

from domains.tenk.segmenter import ITEM_HEADER_RE

from .data import ResearchCanvasDataError, read_source
from .sec_quarters import _exhibit, _filings

_COMPANYFACTS = re.compile(r"/api/xbrl/companyfacts/CIK(\d{10})\.json")
_PRIMARY = re.compile(r"[\w.-]+\.html?", re.ASCII)
_AMOUNT = re.compile(
    r"(?:US\$|USD\s*|\$|€|£|KRW\s*|₩)\s*\(?\d[\d,.]*(?:\s*(?:million|billion|thousand))?"
    r"|\b\d+(?:\.\d+)?\s*(?:%|percent\b|basis points?\b)",
    re.IGNORECASE,
)
_FINANCIAL = re.compile(
    r"\b(?:charges?|expenses?|costs?|cash|profit(?:ability)?|margin|operating income|"
    r"operating loss|(?:adjusted )?EBITDA|sales|revenue|gross merchandise volume)\b",
    re.IGNORECASE,
)
_REALIZED = re.compile(
    r"\b(?:incurred|recognized|recorded|booked|paid|received|contributed|reflected|"
    r"affected|impacted|resulted in|declined|increased|decreased|fell|rose|grew|"
    r"reduced|improved|was|were|completed|experienced|identified|detected|announced)\b",
    re.IGNORECASE,
)
_CONDITIONAL = re.compile(
    r"\b(?:may|might|could|would|intend\w*|expect\w*|potential\w*|anticipat\w*|"
    r"forecast\w*|projected|proposed|hypothetical|should|will)\b",
    re.IGNORECASE,
)
_NEGATIVE = re.compile(r"\b(?:no|not|never|without)\b", re.IGNORECASE)
_NONRECURRING = re.compile(
    r"\b(?:one[- ]time|non[- ]recurring|one[- ]off|discrete)\b", re.IGNORECASE
)
_RECURRING = re.compile(r"\b(?:recurring|structural|each quarter)\b", re.IGNORECASE)
_SEGMENT = re.compile(r"\b(?:segment|reportable unit|business unit)\b", re.IGNORECASE)
_ATTRIBUTION = re.compile(
    r"\b(?:because|due to|driven by|attributable to|as a result of|reflecting|"
    r"contributed to|primarily resulting from|offset by)\b",
    re.IGNORECASE,
)
_CATEGORIES = (
    (
        "보안·운영 사건",
        re.compile(
            r"\b(?:data (?:breach|incident)|security (?:breach|incident)|cybersecurity incident|"
            r"operational disruption|system outage|product recall|fire|flood|earthquake)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "규제·법적 비용",
        re.compile(
            r"\b(?:litigation|settlement|penalt(?:y|ies)|fines?|regulatory investigation|tariffs?|export controls?)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "구조조정·일회 조정",
        re.compile(
            r"\b(?:impairment|restructuring|severance|tax (?:benefit|charge)|"
            r"transaction costs?|integration costs?|divestiture|acquisition)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "운영·수익성 요인",
        re.compile(
            r"\b(?:fulfillment|inventory|labor|freight|shipping|pricing|sales mix|product mix|"
            r"foreign exchange|customer compensation|vouchers?)\b",
            re.IGNORECASE,
        ),
    ),
)
_PERIOD_CONTEXT = re.compile(
    r"\b(?:(?:first|second|third|fourth|fiscal)\s+quarter|quarter\s+(?:and\s+year\s+)?ended|"
    r"quarters? ended|(?:three|six|nine|twelve|3|6|9|12) months ended|"
    r"(?:fiscal )?years? ended)\b",
    re.IGNORECASE,
)


_CFO_DISCUSSION = re.compile(
    r"\b(?:operating cash flows?|cash flows? from operat(?:ions|ing activities)|"
    r"cash from operations|(?:net )?cash (?:provided by|used in)(?: \(used in\))? operating activities)\b",
    re.IGNORECASE,
)
_CFO_DRIVER = re.compile(
    r"\b(?:primary|primarily|mainly|principally|because|due to|driven by|contributed|"
    r"affected|impacted|offset by|attributable|reflec(?:t|ted|ting)|result(?:ed|ing) from)\b",
    re.IGNORECASE,
)
_CFO_CHANGE = re.compile(
    r"\b(?:increase\w*|decrease\w*|change\w*|improv\w*|declin\w*|rose|fell|"
    r"year-over-year|prior year|also impacted|also affected)\b",
    re.IGNORECASE,
)
_CFO_CONTINUATION = re.compile(
    r"^(?:in addition,?\s+)?(?:this|the) (?:increase|decrease|change)\b|"
    r"^(?:in addition,?\s+)?changes in working capital\b",
    re.IGNORECASE,
)
_LIQUIDITY = re.compile(r"^liquidity and capital resources$", re.IGNORECASE)
_CASH_HEADING_STOP = re.compile(
    r"^(?:critical accounting|off.balance.sheet|recent accounting|results of operations|part ii|"
    r"quantitative and qualitative disclosures|controls and procedures)\b",
    re.IGNORECASE,
)
_CASH_LABEL = "영업현금 변동 요인"


def _blocks(raw):
    try:
        root = html.fromstring(raw.encode(), parser=html.HTMLParser(encoding="utf-8"))
    except (ValueError, etree.ParserError):
        return []
    for child in root.xpath(
        "//script|//style|//noscript|//*[local-name()='ix:hidden' or @hidden or @aria-hidden='true' or "
        "contains(translate(@style,'ABCDEFGHIJKLMNOPQRSTUVWXYZ ','abcdefghijklmnopqrstuvwxyz'),'display:none') or "
        "contains(translate(@style,'ABCDEFGHIJKLMNOPQRSTUVWXYZ ','abcdefghijklmnopqrstuvwxyz'),'visibility:hidden')]"
    ):
        child.drop_tree()
    return [
        " ".join(item.text_content().split())
        for item in root.xpath(
            "//*[self::p or self::li or self::div or self::h1 or self::h2 or self::h3]"
            "[not(ancestor::table) and "
            "not(descendant::*[self::p or self::li or self::div or self::h1 or self::h2 or self::h3 or self::table])]"
        )
    ]


def _management_blocks(blocks, form):
    code = "2" if form.startswith("10-Q") else "7"
    active = awaiting_heading = False
    selected = []
    for line in blocks:
        if re.match(
            r"the following discussion and analysis of (?:our |the )?financial condition and results of operations",
            line,
            re.IGNORECASE,
        ):
            active, awaiting_heading = True, False
            continue
        if active and re.match(
            r"(?:quantitative and qualitative disclosures about market risk|controls and procedures|part ii\b)",
            line,
            re.IGNORECASE,
        ):
            break
        heading = ITEM_HEADER_RE.match(line) if len(line) < 160 else None
        management_title = (
            "discussion" in line.casefold() and "analysis" in line.casefold()
        )
        if heading:
            item = heading["code"].upper()
            if active and item == code and not heading["title"].strip():
                # EDGAR inline filings repeat "Item 2" as a page header.
                continue
            active = item == code and management_title
            awaiting_heading = item == code and not management_title
            continue
        if awaiting_heading:
            active = management_title and len(line) < 160
            awaiting_heading = False
            continue
        if active:
            selected.append(line)
    return selected


def _mentions_period(blocks, period):
    month = period.strftime("%B")
    date_pattern = re.compile(
        rf"\b(?:{month}|{month[:3]}\.?)\s+0?{period.day},?\s+{period.year}\b",
        re.IGNORECASE,
    )
    return any(
        (context := _PERIOD_CONTEXT.search(line))
        and date_pattern.search(line, context.start())
        for line in blocks[:35]
    )


def _sentences(blocks):
    for line in blocks:
        # Keep a financial assertion intact. Periods in abbreviations are not sentence breaks.
        for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z][a-z])", line):
            if 45 <= len(sentence) <= 430 and sentence.endswith((".", "!", "?")):
                yield sentence


def _classify(sentence):
    if (
        not _REALIZED.search(sentence)
        or _CONDITIONAL.search(sentence)
        or _NEGATIVE.search(sentence)
    ):
        return None
    amount = bool(_AMOUNT.search(sentence))
    financial = bool(_FINANCIAL.search(sentence))
    if amount and _SEGMENT.search(sentence) and financial:
        label, score = "부문 실적·수익성", 3
    else:
        label = next(
            (label for label, pattern in _CATEGORIES if pattern.search(sentence)), None
        )
        if (
            not label
            or not financial
            or (not amount and not _ATTRIBUTION.search(sentence))
        ):
            return None
        score = 3 if amount else 1
    if re.search(r"operating cash flow|unpaid", sentence, re.IGNORECASE):
        score += 4
    if _ATTRIBUTION.search(sentence):
        score += 1
    if _NONRECURRING.search(sentence):
        qualifier = "회사 공시가 일회성으로 분류"
        score += 1
    elif _RECURRING.search(sentence):
        qualifier = "회사 공시가 반복 요인으로 분류"
    else:
        qualifier = "반복성 미분류"
    return score, label, qualifier


def _filing_url(cik, record):
    accession, primary = record["accession"], record["primary"]
    if not re.fullmatch(
        r"\d{10}-\d{2}-\d{6}", accession or ""
    ) or not _PRIMARY.fullmatch(primary or ""):
        return None
    return f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession.replace('-', '')}/{primary}"


def _liquidity_blocks(blocks):
    """Bound the liquidity discussion when an HTML running title hides the MD&A heading."""
    for index, line in enumerate(blocks):
        if not _LIQUIDITY.fullmatch(line.rstrip(":")):
            continue
        current = []
        for paragraph in blocks[index + 1 : index + 31]:
            if _CASH_HEADING_STOP.match(paragraph) or (
                (heading := ITEM_HEADER_RE.match(paragraph))
                and heading["title"].strip()
            ):
                break
            current.append(paragraph)
        if any(_CFO_DISCUSSION.search(line) for line in current):
            yield from current


def _cash_driver_excerpts(blocks):
    found = []
    for paragraph in blocks:
        anchored = False
        for sentence in _sentences([paragraph]):
            if _CONDITIONAL.search(sentence) or _NEGATIVE.search(sentence):
                continue
            realizes_change = _CFO_CHANGE.search(sentence)
            direct = bool(_CFO_DISCUSSION.search(sentence) and realizes_change)
            related = bool(anchored and _CFO_CONTINUATION.search(sentence))
            if not (direct or related) or not (
                _CFO_DRIVER.search(sentence) or related and _AMOUNT.search(sentence)
            ):
                continue
            anchored |= direct
            weight = (4 if direct else 1) + (2 if _AMOUNT.search(sentence) else 0)
            if _PERIOD_CONTEXT.search(sentence):
                weight += 1
            found.append((weight, sentence))
    return [sentence for _, sentence in sorted(found, key=lambda item: -item[0])[:3]]


def _cash_evidence(raw_blocks, visible_blocks, source, url):
    candidates = _cash_driver_excerpts(visible_blocks)
    if not candidates:
        candidates = _cash_driver_excerpts(_liquidity_blocks(raw_blocks))
        source = source.replace("MD&A", "유동성·자본재원")
    return [
        (100, _CASH_LABEL, "회사 공시 설명", sentence, source, url)
        for sentence in candidates
    ]


def _source_evidence(cik, record, period, *, operating_cash_only=False):
    url = _filing_url(cik, record)
    if not url:
        return []
    form = record["form"]
    if form.startswith("8-K"):
        url = _exhibit(*url.rsplit("/", 1))
        if not url:
            return []
    raw = read_source(url, sec=True, max_bytes=8 * 1024 * 1024)
    blocks = _blocks(raw)
    raw_blocks = blocks
    source_part = "Exhibit 99.1" if form.startswith("8-K") else "MD&A"
    source = f"{form} {source_part} · 제출 {record['filed']}"
    if form.startswith("8-K"):
        if not _mentions_period(blocks, period):
            return []
    else:
        blocks = _management_blocks(blocks, form)
    drivers = (
        _cash_evidence(raw_blocks, blocks, source, url)
        if form in {"10-Q", "10-K"}
        else []
    )
    if operating_cash_only:
        return drivers
    snippets = [
        (score, label, qualifier, sentence, source, url)
        for sentence in _sentences(blocks)
        if (match := _classify(sentence)) is not None
        for score, label, qualifier in [match]
    ]
    return drivers + sorted(snippets, key=lambda item: -item[0])[:8]


def _read_evidence(cik, record, period, *, operating_cash_only=False):
    try:
        return _source_evidence(
            cik, record, period, operating_cash_only=operating_cash_only
        )
    except ResearchCanvasDataError:
        return []


def filing_events(
    company, cutoff, *, operating_cash_only=False
) -> tuple[list[str], list[list[str]]]:
    """Preserve original scopes. Cash-only comparisons read one period-matched report per issuer."""
    link = urlsplit(company.get("link") or "")
    match = _COMPANYFACTS.fullmatch(link.path)
    if (
        link.scheme != "https"
        or link.netloc != "data.sec.gov"
        or not match
        or not company.get("rows")
    ):
        return [], []
    cik = match[1]
    cutoff_day = date.fromisoformat(cutoff)
    period = date.fromisoformat(company["rows"][-1]["end"])
    if period > cutoff_day:
        return [], []
    try:
        records = _filings(cik, cutoff_day)
    except ResearchCanvasDataError:
        return [], []
    periodic = next(
        (r for r in records if r["form"] in {"10-Q", "10-K"} and r["end"] == period),
        None,
    )
    release = next(
        (
            r
            for r in records
            if r["form"] in {"8-K", "8-K/A"}
            and "2.02" in re.split(r"[,\s]+", r["items"] or "")
            and 0 <= (r["filed"] - period).days <= 75
        ),
        None,
    )
    chosen = (
        [record for record in (periodic,) if record]
        if operating_cash_only
        else [record for record in (periodic, release) if record]
    )
    if not chosen:
        return [], []
    if operating_cash_only:
        evidence = _read_evidence(cik, chosen[0], period, operating_cash_only=True)
    else:
        with ThreadPoolExecutor(max_workers=2) as executor:
            grouped = executor.map(
                lambda record: _read_evidence(cik, record, period), chosen
            )
            evidence = sorted(
                (item for group in grouped for item in group), key=lambda item: -item[0]
            )
    notes, sources = [], {}
    seen = set()
    per_category: dict[str, int] = {}
    other_count = 0
    for _, label, qualifier, sentence, source, url in evidence:
        if label != _CASH_LABEL and other_count >= 5:
            continue
        key = re.sub(r"\W+", "", sentence.casefold())
        if key in seen or per_category.get(label, 0) >= (
            3 if label == _CASH_LABEL else 2
        ):
            continue
        seen.add(key)
        per_category[label] = per_category.get(label, 0) + 1
        other_count += label != _CASH_LABEL
        sources.setdefault(url, source)
        notes.append(
            f"{label} · {qualifier} · {period} 기준 · [{source}]({url}) · “{sentence}”"
        )
        if len(notes) >= (3 if operating_cash_only else 8):
            break
    if operating_cash_only:
        return notes, [[label, url] for url, label in sources.items()]
    if notes:
        if any("unpaid" in n.lower() for n in notes):
            notes.append(
                "미지급 비용은 손익과 현금 유출의 시점이 다릅니다. 향후 지급액을 FCF에 반영하면 같은 의무를 순부채에서 다시 차감하지 않습니다."
            )
        notes.append(
            "부문 조정이익은 현금흐름이 아닙니다. 비용 총액과 내역은 겹칠 수 있습니다. 다음 실적에서 본업 마진 회복과 손실 부문 축소가 동반되면 회복 가설이 강화되고, 반대라면 약화됩니다."
        )
        notes.append(
            "위 금액과 요인은 회사 공시의 범위 그대로 표시했습니다. 표준 FCF·FCFF에 재가산하거나 차감하지 않았습니다."
        )
    return notes, [[label, url] for url, label in sources.items()]
