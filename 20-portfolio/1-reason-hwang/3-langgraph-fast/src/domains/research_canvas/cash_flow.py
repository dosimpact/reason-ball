"""Point-in-time US GAAP consolidated cash flows. No issuer-specific mappings."""

import itertools
import math
import re
from datetime import date, timedelta
from xml.etree import ElementTree as etree

from bs4 import BeautifulSoup
import lxml.etree as lxml_etree
import lxml.html as html

from .data import ResearchCanvasDataError, read_sec_json, read_source, sec_symbols
from .sec_quarters import _exhibit
from .share_basis import select_share_basis

TAGS = {
    "cfo": ("NetCashProvidedByUsedInOperatingActivities",),
    "capex": ("PaymentsToAcquirePropertyPlantAndEquipment",),
    "sales": (
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "Revenues",
        "SalesRevenueNet",
    ),
    "inventory": ("IncreaseDecreaseInInventories",),
    "receivables": ("IncreaseDecreaseInAccountsReceivable",),
    "payables": ("IncreaseDecreaseInAccountsPayable",),
    "sbc": ("ShareBasedCompensation",),
    "lease_principal": ("FinanceLeasePrincipalPayments",),
}
TREASURY = "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/pages/xml?data=daily_treasury_yield_curve&field_tdr_date_value="


def treasury(as_of):
    for year in (int(as_of[:4]), int(as_of[:4]) - 1):
        url = TREASURY + str(year)
        raw = read_source(url)
        if "<!DOCTYPE" in raw or "<!ENTITY" in raw:
            raise ValueError("unexpected XML declaration")
        data = etree.fromstring(
            raw.encode(),
        )
        rows = [
            (node.findtext("{*}NEW_DATE", "")[:10], node.findtext("{*}BC_10YEAR"))
            for node in data.findall(".//{*}properties")
        ]
        valid = [
            (day, float(rate))
            for day, rate in rows
            if day and day <= as_of and rate and math.isfinite(float(rate))
        ]
        if valid:
            day, rate = max(valid)
            return day, rate, url
    raise ResearchCanvasDataError("미 국채 기준일 누락")


def duration(start, end):
    return (date.fromisoformat(end) - date.fromisoformat(start)).days + 1


def facts_by_period(facts, tag, cutoff, unit="USD"):
    result = {}
    for row in facts.get(tag, {}).get("units", {}).get(unit, []):
        if (
            row["form"] not in ("10-Q", "10-K", "10-Q/A", "10-K/A")
            or not row["end"] <= row["filed"] <= cutoff
        ):
            continue
        if not math.isfinite(row["val"]):
            continue
        key = (row.get("start"), row["end"])
        old = result.get(key)
        if not old or (row["filed"], row["accn"]) > (old["filed"], old["accn"]):
            result[key] = row
    return result


def standalone(series):
    quarters = {}
    for (start, end), row in sorted(series.items()):
        if not start:
            continue
        options = (
            [None]
            if 78 <= duration(start, end) <= 100
            else [
                r
                for (s, e), r in series.items()
                if s == start
                and 78 <= duration(e, end) - 1 <= 100
                and duration(start, end) <= 380
            ]
        )
        if len(options) != 1:
            continue
        prior = options[0]
        beginning = (
            (date.fromisoformat(prior["end"]) + timedelta(days=1)).isoformat()
            if prior
            else start
        )
        key = beginning, end
        value = row["val"] - (prior["val"] if prior else 0)
        prev = quarters.get(key)
        if prev and prev[0] != value:
            quarters[key] = (None, [])
        elif not prev or not prior:
            quarters[key] = (value, [row, prior] if prior else [row])
    return quarters


def verify_inline(html, checks):
    doc = BeautifulSoup(re.sub(r"^\s*<\?xml.*?\?>", "", html), "lxml")
    contexts = {}
    for c in doc.find_all("xbrli:context"):
        if c.find(["xbrldi:explicitmember", "xbrldi:typedmember"]):
            continue
        contexts[c.get("id")] = tuple(
            n.get_text(strip=True)
            for n in c.find_all(["xbrli:startdate", "xbrli:enddate"])
        )
    units = {
        str(u.get("id"))
        for u in doc.find_all("xbrli:unit")
        if u.get_text(strip=True).upper().split(":")[-1] == "USD"
    }
    result = {}
    for tag, row in checks.items():
        values = set()
        for n in doc.find_all("ix:nonfraction", attrs={"name": "us-gaap:" + tag}):
            if n.get("unitref") not in units or contexts.get(n.get("contextref")) != (
                row["start"],
                row["end"],
            ):
                continue
            try:
                values.add(
                    float(n.get_text(strip=True).replace(",", ""))
                    * 10 ** int(str(n.get("scale") or 0))
                    * (-1 if n.get("sign") == "-" else 1)
                )
            except (ValueError, OverflowError):
                continue
        result[tag] = (
            "미확인" if not values else "일치" if values == {row["val"]} else "충돌"
        )
    return result


def _table_rows(table):
    return [
        [
            (" ".join(cell.text_content().split()), int(cell.get("colspan") or 1))
            for cell in row.xpath("./td|./th")
        ]
        for row in table.xpath("./tr|./thead/tr|./tbody/tr")
    ]


def _table_columns(row):
    cursor = 0
    for text, width in row:
        yield cursor, cursor + width, text
        cursor += width


def _reported_q4_sales(raw: str, period_end: str) -> tuple[float, int] | None:
    """Return the direct consolidated quarterly amount and publication scale."""
    try:
        document = html.fromstring(
            raw.encode(), parser=html.HTMLParser(encoding="utf-8")
        )
        end = date.fromisoformat(period_end)
    except (ValueError, lxml_etree.ParserError):
        return None
    period_shorthand = re.compile(
        rf"\b(?:quarter|three months)\s+ended\s+{end:%B}\s+0?{end.day}\b",
        re.IGNORECASE,
    )
    amounts = set()
    for table in document.xpath("//table"):
        preceding = table.xpath(
            "preceding::*[self::div or self::p][not(descendant::table)]"
            "[not(ancestor::table)][normalize-space()][position() <= 5]"
        )
        captions = " ".join(" ".join(item.text_content().split()) for item in preceding)
        if not re.search(
            r"\bconsolidated statements? of (?:income|operations|earnings)\b",
            captions,
            re.IGNORECASE,
        ):
            continue
        units = re.search(
            r"\bin\s+(?:US\s*\$\s*|USD\s+|\$\s*)?(millions|thousands|billions)\b",
            captions,
            re.IGNORECASE,
        )
        if not units or re.search(r"\b(?:CAD|AUD|SGD|HKD|EUR|CNY|KRW|JPY)\b", captions):
            continue
        if table.xpath(
            "./tr/*[@rowspan]|./thead/tr/*[@rowspan]|./tbody/tr/*[@rowspan]"
        ):
            continue
        rows = _table_rows(table)
        names = [row[0][0].casefold().strip(":") for row in rows if row]
        if not any(
            re.match(
                r"(?:operating income|income from operations|costs and expenses|gross profit)\b",
                name,
            )
            for name in names
        ):
            continue
        for index, row in enumerate(rows[:8]):
            for left, right, label in _table_columns(row):
                if not period_shorthand.search(label):
                    continue
                if re.search(r"\b\d{4}\b", label):
                    windows = (
                        [(left, right)] if re.search(rf"\b{end.year}\b", label) else []
                    )
                else:
                    windows = [
                        (a, b)
                        for following in rows[index + 1 : index + 4]
                        for a, b, year in _table_columns(following)
                        if year == str(end.year) and left <= a < b <= right
                    ]
                for a, b in set(windows):
                    for amount_row in rows:
                        if not amount_row or amount_row[0][0].casefold().strip(
                            ":"
                        ) not in {
                            "net sales",
                            "total net sales",
                            "revenues",
                            "revenue",
                            "total revenues",
                            "total revenue",
                        }:
                            continue
                        tokens = [
                            value
                            for lo, hi, value in _table_columns(amount_row)
                            if a <= lo < hi <= b and value
                        ]
                        if len(tokens) not in (1, 2):
                            continue
                        if not (
                            tokens[0] == "$"
                            or tokens[-1].startswith("$")
                            or "USD" in captions
                        ):
                            continue
                        value = tokens[-1].lstrip("$").replace(",", "").strip()
                        if not re.fullmatch(r"\d+(?:\.\d+)?", value):
                            continue
                        scale = {
                            "thousands": 10**3,
                            "millions": 10**6,
                            "billions": 10**9,
                        }[units[1].casefold()]
                        precision = scale / 10 ** len(value.partition(".")[2])
                        amounts.add((float(value) * scale, int(precision)))
    if len(amounts) == 1:
        return amounts.pop()
    return None


def _direct_q4_exhibit(recent, urls, annual, period, cutoff, fetch):
    annual_date = date.fromisoformat(annual["filed"])
    for index, form in enumerate(recent["form"]):
        filed = recent["filingDate"][index]
        item_codes = re.split(r"[,\s]+", recent["items"][index] or "")
        accession = recent["accessionNumber"][index]
        if (
            form not in {"8-K", "8-K/A"}
            or "2.02" not in item_codes
            or not period[1] <= filed <= cutoff
            or abs((date.fromisoformat(filed) - annual_date).days) > 10
            or accession not in urls
        ):
            continue
        try:
            url = _exhibit(*urls[accession].rsplit("/", 1))
            if not url:
                return None
            raw = fetch(read_source, url, sec=True, max_bytes=6 * 1024 * 1024)
        except ResearchCanvasDataError:
            return None
        amount = _reported_q4_sales(raw, period[1])
        if amount:
            value, scale = amount
            urls[accession] = url
            return (
                value,
                scale,
                {
                    "accn": accession,
                    "form": form,
                    "filed": filed,
                },
            )
        # Keep the expense bounded to one candidate per distinct annual period.
        return None
    return None


def _reconcile_q4_sales(symbol, facts, cutoff, recent, urls, metrics, fetch):
    lines = []
    recent_quarters = sorted(metrics["cfo"])[-8:]
    for period in reversed(recent_quarters):
        comparisons = []
        for tag in TAGS["sales"]:
            fact = facts_by_period(facts, tag, cutoff)
            for (start, end), row in fact.items():
                if (
                    not start
                    or end != period[1]
                    or not row["form"].startswith("10-K")
                    or not 350 <= duration(start, end) <= 380
                ):
                    continue
                prior_day = (
                    date.fromisoformat(period[0]) - timedelta(days=1)
                ).isoformat()
                prior = fact.get((start, prior_day))
                if (
                    prior
                    and prior["form"].startswith("10-Q")
                    and 255 <= duration(start, prior_day) <= 285
                ):
                    comparisons.append((tag, fact.get(period), row, prior))
        if not comparisons:
            continue
        tag, direct, annual, nine = comparisons[0]
        if annual["accn"] not in urls or nine["accn"] not in urls:
            continue
        residual = annual["val"] - nine["val"]
        if residual <= 0:
            continue
        proof = None
        if direct and (url := urls.get(direct["accn"])):
            try:
                audit = verify_inline(fetch(read_source, url, sec=True), {tag: direct})
                if audit[tag] == "일치":
                    proof = direct["val"], None, direct
            except ResearchCanvasDataError:
                pass
        if proof is None:
            proof = _direct_q4_exhibit(recent, urls, annual, period, cutoff, fetch)
        if proof is None:
            if period in metrics["sales"] and metrics["sales"][period][0] == residual:
                lines.append(
                    f"{symbol} {period[1]} Q4 매출 · 직접 분기값 원문 미확인. 연간({annual['filed']} 제출) − 9개월({nine['filed']} 제출) 차감값 {millions(residual)}백만 USD와 일치합니다."
                )
            continue
        received, scale, supporting = proof
        if received <= 0:
            continue
        diff = received - residual
        source_link = urls[supporting["accn"]]
        lines.append(
            f"{symbol} {period[1]} 종료 Q4 매출(백만 USD) · 직접 공시 {millions(received)} "
            f"[{supporting['form']} 제출 {supporting['filed']}]({source_link}) / "
            f"연간 {millions(annual['val'])} [{annual['form']} 제출 {annual['filed']}]({urls[annual['accn']]})"
            f" − 9개월 {millions(nine['val'])} [{nine['form']} 제출 {nine['filed']}]({urls[nine['accn']]})"
            f" = 차감 산식 {millions(residual)}."
        )
        if diff and (scale is None or abs(diff) > 1.5 * scale):
            lines.append(
                f"{symbol} · 위 두 경로 차이 {millions(diff)}백만 USD · 원인 확인 전 Q4 매출 비교 보류."
            )
            metrics["sales"].pop(period, None)
            continue
        if diff:
            lines.append(
                f"{symbol} · 직접값과 차감값 차이 {millions(diff)}백만 USD. 공개 표의 표시 정밀도상 "
                "반올림 영향을 배제할 수 없습니다. 같은 기간의 직접 공시값을 우선 적용했습니다."
            )
        metrics["sales"][period] = (received, [supporting, annual, nine])
    return lines


def _share_evidence(cik, recent, urls, reporting_end, cutoff, fetch):
    candidates = [
        (filed, urls[accession])
        for form, accession, end, filed in zip(
            recent["form"],
            recent["accessionNumber"],
            recent["reportDate"],
            recent["filingDate"],
            strict=True,
        )
        if form in {"10-Q", "10-K", "10-Q/A", "10-K/A"}
        and end == reporting_end
        and end <= filed <= cutoff
        and accession in urls
    ]
    for filed, url in sorted(candidates, reverse=True)[:2]:
        try:
            raw = fetch(read_source, url, sec=True)
            basis = select_share_basis(
                raw, cik=cik, reporting_end=reporting_end, filed=filed, cutoff=cutoff
            )
        except ResearchCanvasDataError:
            continue
        if basis:
            return {**basis, "filed": filed, "url": url}
    return None


def load_company(symbol, cutoff, fetch):
    cik = next((s["cik"] for s in sec_symbols() if s["ticker"] == symbol), None)
    if not cik:
        raise ResearchCanvasDataError("SEC 티커 미확인")
    root = "https://data.sec.gov/"
    link = f"{root}api/xbrl/companyfacts/CIK{cik}.json"
    info = fetch(read_sec_json, f"{root}submissions/CIK{cik}.json")
    facts = fetch(read_sec_json, link)["facts"]["us-gaap"]
    recent = info["filings"]["recent"]
    urls = {
        a: f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{a.replace('-', '')}/{doc}"
        for a, doc in zip(
            recent["accessionNumber"], recent["primaryDocument"], strict=True
        )
        if re.fullmatch(r"\d{10}-\d{2}-\d{6}", a)
        and re.fullmatch(r"[\w.-]+\.html?", doc)
    }
    metrics = {}
    sales_disputes = {}
    reconciliation = []
    checks = {}
    capex_tag = TAGS["capex"][0]
    for key, tags in TAGS.items():
        series = {}
        if key == "capex":
            alternatives = (*tags, "PaymentsToAcquireProductiveAssets")
            capex_tag = max(
                alternatives,
                key=lambda tag: max(
                    (end for _, end in facts_by_period(facts, tag, cutoff)), default=""
                ),
            )
            tags = (capex_tag,)
        for tag in tags:
            raw = facts_by_period(facts, tag, cutoff)
            for period, pair in standalone(raw).items():
                if key == "sales" and pair[0] is None:
                    if period in raw:
                        sales_disputes[period] = (tag, raw[period])
                    continue
                series.setdefault(period, pair)
            if key in ("capex", "cfo") and raw:
                checks[tag] = max(
                    raw.values(),
                    key=lambda r: (
                        r["end"],
                        r["filed"],
                        -duration(r["start"], r["end"]),
                    ),
                )
        metrics[key] = series
    for period in sorted(metrics["cfo"])[-8:]:
        if period in sales_disputes:
            tag, reported = sales_disputes[period]
            metrics["sales"].pop(period, None)
            url = urls.get(reported["accn"])
            if url and len(reconciliation) < 2:
                try:
                    audit = verify_inline(
                        fetch(read_source, url, sec=True), {tag: reported}
                    )
                    if audit[tag] == "일치":
                        metrics["sales"][period] = (reported["val"], [reported])
                        reconciliation.append(
                            f"{symbol} {period[1]} 누적 차감액과 불일치 · 원문에서 독립 분기 매출 {millions(reported['val'])}백만 USD 확인 후 우선 적용."
                        )
                except ResearchCanvasDataError:
                    pass
            if period not in metrics["sales"]:
                reconciliation.append(
                    f"{symbol} {period[1]} 단독 매출과 누적 차감액 충돌 · 미확인"
                )
    reconciliation.extend(
        _reconcile_q4_sales(symbol, facts, cutoff, recent, urls, metrics, fetch)
    )
    rows = []
    for period in sorted(metrics["cfo"])[-10:]:
        cells = {k: m.get(period, (None, [])) for k, m in metrics.items()}
        row = {k: v for k, (v, _) in cells.items()}
        refs = [r for _, (_, sources) in cells.items() for r in sources]
        if row["cfo"] is None or row["capex"] is None or row["capex"] < 0 or not refs:
            continue
        row["fcf"] = row["cfo"] - row["capex"]
        row["margin"] = (
            100 * row["fcf"] / row["sales"]
            if row["sales"] and row["sales"] > 0
            else None
        )
        rows.append(
            dict(
                row,
                start=period[0],
                end=period[1],
                filed=max(r["filed"] for r in refs),
                links=sorted({urls.get(r["accn"], link) for r in refs}),
            )
        )
    if not rows:
        raise ResearchCanvasDataError("동일 기간 USD 영업현금흐름과 현금 설비투자 누락")
    end = rows[-1]["end"]

    def latest(tag):
        return facts_by_period(facts, tag, cutoff).get((None, end), {}).get("val")

    diluted = facts_by_period(
        facts, "WeightedAverageNumberOfDilutedSharesOutstanding", cutoff, "shares"
    )
    current_diluted = diluted.get((rows[-1]["start"], end), {})
    shares = current_diluted.get("val")
    share_basis = _share_evidence(cik, recent, urls, end, cutoff, fetch)
    prior_quarter = _prior_period(rows[-1], rows)
    prior_diluted = (
        diluted.get((prior_quarter["start"], prior_quarter["end"]), {})
        if prior_quarter
        else {}
    )
    prior_shares = prior_diluted.get("val")
    share_links = sorted(
        {urls.get(r["accn"], link) for r in (current_diluted, prior_diluted) if r}
    )

    from .debt_basis import reconcile_debt

    balance = facts_by_period(facts, "LongTermDebt", cutoff).get((None, end), {})
    balance_url = urls.get(balance.get("accn"))

    def read_balance():
        if not balance_url:
            return ""
        try:
            return fetch(read_source, balance_url, sec=True)
        except ResearchCanvasDataError:
            return ""

    debt, basis = reconcile_debt(latest, end, read_balance)
    reconciliation.append(
        basis + (f" [재무상태표]({balance_url})" if balance_url else "")
    )
    short = latest("ShortTermBorrowings")
    cash = latest("CashAndCashEquivalentsAtCarryingValue")
    audit = {k: "미확인" for k in checks}
    if checks and len({r["accn"] for r in checks.values()}) == 1:
        url = urls.get(next(iter(checks.values()))["accn"])
        if url:
            try:
                audit = verify_inline(fetch(read_source, url, sec=True), checks)
            except ResearchCanvasDataError:
                pass
    latest_end = max(
        (
            day
            for day, form, filed in zip(
                recent["reportDate"], recent["form"], recent["filingDate"], strict=True
            )
            if form in ("10-Q", "10-K", "10-Q/A", "10-K/A") and filed <= cutoff
        ),
        default=end,
    )
    release = None
    for idx, form in enumerate(recent["form"]):
        if (
            form == "8-K"
            and "2.02" in recent["items"][idx].split(",")
            and end <= recent["filingDate"][idx] <= cutoff
            and duration(end, recent["filingDate"][idx]) <= 90
            and (url := urls.get(recent["accessionNumber"][idx]))
        ):
            release = tuple(url.rsplit("/", 1))
            break
    return {
        "symbol": symbol,
        "release": release,
        "reconciliation": reconciliation,
        "sector_name": info.get("sicDescription"),
        "sector": info.get("sic"),
        "capex_tag": capex_tag,
        "rows": rows,
        "shares": shares,
        "share_basis": share_basis,
        "prior_shares": prior_shares,
        "share_links": share_links,
        "debt": debt,
        "short": short,
        "cash": cash,
        "audit": audit,
        "link": link,
        "stale": latest_end > end or duration(end, cutoff) > 155,
    }


def continuous(rows):
    return len(rows) == 4 and all(
        duration(a["end"], b["start"]) == 2 for a, b in itertools.pairwise(rows)
    )


def millions(value):
    return "미확인" if value is None else f"{value / 1e6:z,.2f}"


_WORKING_CAPITAL = (
    ("inventory", "재고", -1),
    ("receivables", "매출채권", -1),
    ("payables", "매입채무", 1),
)


def _prior_period(row, rows):
    peers = [
        candidate
        for candidate in rows
        if 355 <= duration(candidate["end"], row["end"]) <= 375
        and 355 <= duration(candidate["start"], row["start"]) <= 375
    ]
    return peers[0] if len(peers) == 1 else None


def _selected_working_capital(rows):
    if any(row.get(key) is None for row in rows for key, _, _ in _WORKING_CAPITAL):
        return None
    return sum(sign * row[key] for row in rows for key, _, sign in _WORKING_CAPITAL)


def _filing_refs(rows, *, extra=()):
    links = dict.fromkeys(link for row in rows for link in row.get("links", ()))
    links.update(dict.fromkeys(extra))
    bounded = list(links)[-3:]
    return (
        " · "
        + ", ".join(f"[공시 {index}]({link})" for index, link in enumerate(bounded, 1))
        if bounded
        else ""
    )


def _cash_change_analysis(symbol, latest, prior, *, capex_proxy):
    cfo = latest["cfo"] - prior["cfo"]
    capex = latest["capex"] - prior["capex"]
    fcf = cfo - capex
    positive_sales = all(
        row.get("sales") and row["sales"] > 0 for row in (latest, prior)
    )
    note = (
        f"{symbol} {latest['end']} vs {prior['end']} · 전년 동기 ΔFCF {millions(fcf)}"
        f" = Δ영업현금 {millions(cfo)} − Δ현금 설비투자 {millions(capex)} (USD 백만)."
    )
    evidence = [note + _filing_refs([prior, latest])]
    cfo_margin_change = None
    if positive_sales:
        cfo_margin_change = 100 * (
            latest["cfo"] / latest["sales"] - prior["cfo"] / prior["sales"]
        )
        capex_share_change = 100 * (
            latest["capex"] / latest["sales"] - prior["capex"] / prior["sales"]
        )
        evidence.append(
            f"{symbol} 매출 대비 전년 동기 변화 · 영업현금 비율 {cfo_margin_change:+z.2f}%p, "
            f"현금 설비투자 비율 {capex_share_change:+z.2f}%p."
        )
    elif cfo > 0:
        evidence.append(
            f"{symbol} 매출 미확인 · 영업현금 증가가 현금 전환율 개선인지 확인할 수 없습니다."
        )
    if capex > 0 and fcf < 0 and cfo >= 0 and not capex_proxy:
        evidence.append(
            f"{symbol} 지출 증가가 영업현금 증가를 웃돌아 FCF가 줄었습니다. 투자 용도별 인과는 별도 공시가 필요합니다."
        )
    elif capex > 0 and fcf >= 0 and not capex_proxy:
        evidence.append(
            f"{symbol} 현금 설비투자가 늘었지만 전사 영업현금 증가가 이를 상쇄했습니다."
        )
    elif cfo < 0:
        evidence.append(
            f"{symbol} 영업현금도 감소했습니다. 설비투자 변화만으로 FCF 변화를 설명할 수 없습니다."
        )
    a, b = _selected_working_capital([latest]), _selected_working_capital([prior])
    selected_effect = a - b if a is not None and b is not None else None
    if selected_effect is not None:
        evidence.append(
            f"{symbol} 재고·채권·채무 현금 기여 변화 {millions(selected_effect)}백만 USD. "
            f"이 세 항목을 제거한 영업현금 변화는 {millions(cfo - selected_effect)}백만 USD입니다."
        )
        if cfo > 0 and selected_effect >= cfo:
            evidence.append(
                f"{symbol} 이 세 운전자본 항목을 제거하면 영업현금 증가가 남지 않습니다."
            )
    elif cfo > 0:
        evidence.append(
            f"{symbol} 운전자본 재분류 영향은 미확인입니다. 영업현금 증가를 구조적 개선으로 단정할 수 없습니다."
        )
    evidence.append(
        f"{symbol} 다음 동기 비교의 전환 기준 · Δ영업현금 ≥ Δ현금 설비투자이면 ΔFCF가 0 이상입니다. "
        "영업현금 비율이 동시에 하락하거나 재고·채권·채무 효과 제거 후 영업현금이 감소하면 영업력 약화 가설을 다시 검토합니다."
    )
    against_operating_deterioration = (
        cfo > 0
        and cfo_margin_change is not None
        and cfo_margin_change >= 0
        and (selected_effect is None or selected_effect < cfo)
    )
    return evidence, against_operating_deterioration


def compare(companies, *, ai=False, highlights=None, peer_only=False):
    if highlights is None:
        highlights = []
    drivers = []
    margins = []
    matched = []
    growing = []
    proxies = []
    periods = (
        set.intersection(
            *({(r["start"], r["end"]) for r in c["rows"]} for c in companies)
        )
        if companies
        else set()
    )
    common = sorted(periods)[-4:]
    aligned = len(common) == 4 and continuous(
        [{"start": start, "end": end} for start, end in common]
    )
    lines = []
    table = []
    for c in companies:
        audit = " · ".join(
            f"{label} {c['audit'].get(c['capex_tag'] if key == 'capex' else TAGS[key][0], '미확인')}"
            for key, label in [("cfo", "CFO"), ("capex", "CapEx")]
        )
        if c["capex_tag"] != "PaymentsToAcquirePropertyPlantAndEquipment":
            proxies.append(c["symbol"])
            lines.append(
                c["symbol"]
                + " · 유형자산 단독 지출 대신 생산자산 취득 현금을 사용한 대용치. 범위 차이로 마진 순위 비교 제외."
            )
        sector = c["sector"] or "미확인"
        lines.append(
            f"{c['symbol']} · SEC SIC {sector} {c.get('sector_name') or ''} · 최신 누적/분기 원문 대조 {audit}"
            + (" · 최신 공시 반영 미확인" if c["stale"] else "")
        )
        lines.extend(c.get("reconciliation", []))
        selected = [r for r in c["rows"] if (r["start"], r["end"]) in common]
        if not continuous(selected):
            lines.append(
                "공통 연속 4분기 부족. 개별 최신 분기만 표시하며 직접 비교하지 않습니다."
            )
            selected = c["rows"][-4:]
        changes = []
        for r in selected:
            prior = _prior_period(r, c["rows"])
            change = "미확인"
            links = list(r["links"])
            if prior:
                delta_cfo = r["cfo"] - prior["cfo"]
                change = f"Δ {delta_cfo / 1e6:+z,.2f} USD 백만"
                links = list(dict.fromkeys(links + prior["links"]))
                if r["margin"] is not None and prior["margin"] is not None:
                    move = r["margin"] - prior["margin"]
                    change += f" / Δ {move:+z.2f}%p"
                else:
                    move = None
                changes.append((r, prior, delta_cfo, move, r["capex"] - prior["capex"]))
            table.append(
                [
                    c["symbol"],
                    r["start"] + " ~ " + r["end"],
                    r["filed"],
                    *[millions(r[k]) for k in ("sales", "cfo", "capex", "fcf", "sbc")],
                    "미확인" if r["margin"] is None else f"{r['margin']:z.2f}%",
                    change,
                    links,
                ]
            )
        if changes:
            latest, earlier, cfo_change, margin_change, investment = changes[-1]
            exposure, counterevidence = _cash_change_analysis(
                c["symbol"], latest, earlier, capex_proxy=c["symbol"] in proxies
            )
            if counterevidence:
                growing.append(c["symbol"])
            delta_note = (
                f"{latest['end']} 전년 동기 대비 변화 · Δ영업현금 {cfo_change / 1e6:+z,.2f} USD 백만, "
                f"Δ현금 설비투자 {investment / 1e6:+z,.2f} USD 백만"
                + (
                    f", ΔFCF 마진 {margin_change:+z.2f}%p."
                    if margin_change is not None
                    else ", ΔFCF 마진 미확인."
                )
            )
            drivers.append(f"{c['symbol']} {delta_note}")
            stronger = sum(cfo > 0 for _, _, cfo, _, _ in changes)
            improved = sum(
                margin is not None and margin >= 0 for _, _, _, margin, _ in changes
            )
            margin_count = sum(margin is not None for _, _, _, margin, _ in changes)
            lines.append(
                f"{c['symbol']} · 전년 동기 대조 가능 {len(changes)}개 중 영업현금 증가 {stronger}개, "
                f"마진 확인 {margin_count}개 중 유지·개선 {improved}개. {delta_note}"
            )
            lines.extend(exposure)
        if continuous(selected) and all(
            r["sales"] and r["sales"] > 0 for r in selected
        ):
            revenue = sum(r["sales"] for r in selected)
            cash = sum(r["fcf"] for r in selected)
            if aligned and not c["stale"] and "충돌" not in c["audit"].values():
                matched.append((cash / revenue, c["symbol"], revenue, cash))
            margins.append(f"{c['symbol']} {100 * cash / revenue:z.2f}%")
            scope = "공통 기간" if aligned else "개별 기간 · 직접 비교 불가"
            lines.append(
                f"{c['symbol']} · {scope} · {selected[0]['start']} ~ {selected[-1]['end']} TTM FCF 마진 "
                f"{100 * cash / revenue:z.2f}% = {millions(cash)} / {millions(revenue)} (USD 백만)."
            )
    if len(matched) == len(companies) == 2 and not proxies:
        (low, lag, sales, cash), (high, leader, _, _) = sorted(matched)
        gap = high * sales - cash
        if math.isclose(low, high, abs_tol=1e-12):
            highlights.append(
                "두 회사의 공통 TTM FCF 마진이 같습니다. 다른 조건이 같다면 양의 순증부터 우위가 생깁니다."
            )
        else:
            crossover = (
                f"마진 손익분기 · {leader} 대비 {lag}의 격차 {(high - low) * 100:.3f}%p. "
                f"{lag}의 매출과 {leader} 마진을 고정하면 {lag}의 Δ영업현금 − Δ현금 설비투자가 "
                f"약 {millions(gap)}백만 USD에서 동률, 이를 초과하면 역전됩니다. "
                "다음 실적의 갱신 TTM에서 재검산하세요. 매출·상대 마진이 바뀌면 기준도 달라지며 기업가치 순위는 아닙니다."
            )
            lines.append(crossover)
            highlights.append(crossover)
    if len(companies) > 1:
        lines.append(
            "연결 기준 · SIC 일치도 사업부 동질성을 보장하지 않습니다. 부문별 현금흐름이 없어 연결 현금흐름을 특정 사업에 귀속하거나 사업별 배수에 대입하지 않습니다."
        )
    lines.append(
        "반증 점검 · 설비투자가 늘어도 영업현금 증가가 더 크면 FCF는 개선됩니다. 계절성·운전자본과 리스 전환도 확인하세요."
    )
    if ai:
        lines.append(
            "총 설비투자만으로 AI 투자액을 분리하거나 인과를 단정할 수 없습니다."
        )
    if ai and not peer_only:
        highlights.append(
            "연결 현금흐름만으로 AI 투자가 현금 창출력을 악화시켰다고 단정할 수 없습니다. "
            + (
                ", ".join(growing)
                + "의 전년 동기 영업현금이 늘고 매출 대비 현금 비율이 유지되거나 개선돼 영업력 약화 가설에 대한 반증 단서가 있습니다."
                if growing
                else "영업현금 자체의 변화와 투자 지출을 분리해 봐야 합니다."
            )
        )
    if aligned and len(margins) == len(companies):
        highlights.append(
            f"{common[0][0]}~{common[-1][1]} TTM FCF 마진은 "
            + ", ".join(margins)
            + "입니다."
        )
    else:
        highlights.append("공통 기간 또는 매출 미확인으로 직접 비교를 보류합니다.")
    if not peer_only:
        highlights.extend(drivers)
    if proxies:
        highlights.append(
            ", ".join(proxies)
            + " 설비투자는 생산자산 취득 현금 대용치이므로 마진 순위를 매기지 않습니다."
        )
    if len(companies) > 1:
        highlights.append(
            "사업 구성이 달라 연결 수치를 개별 사업에 귀속할 수 없습니다."
        )
    return table, lines


def _implied_recovery_sales(args):
    """Find the implied sales CAGR at the fixed target margin, within stated bounds."""
    from .valuation import recovery_projection

    discount = args.discount_pct / 100
    terminal_growth = args.terminal_growth_pct / 100
    target = args.price * args.shares + args.net_debt

    def residual(growth):
        forecasts = recovery_projection(
            args, growth / 100, args.target_margin_pct / 100
        )
        present = sum(
            cash / (1 + discount) ** year for year, _, _, cash in forecasts[1:]
        )
        last = forecasts[-1][3]
        terminal = last * (1 + terminal_growth) / (discount - terminal_growth)
        return present + terminal / (1 + discount) ** args.years - target

    # A negative starting margin can make a low-growth trajectory nonmonotone.
    grid = [(growth, residual(growth)) for growth in range(-25, 51)]
    zeros = [growth for growth, gap in grid if math.isclose(gap, 0, abs_tol=1e-9)]
    brackets = [(a, b) for (a, x), (b, y) in itertools.pairwise(grid) if x * y < 0]
    if len(zeros) + len(brackets) != 1:
        return None
    if zeros:
        return float(zeros[0])
    low, high = brackets[0]
    for _ in range(50):
        mid = (low + high) / 2
        if residual(low) * residual(mid) > 0:
            low = mid
        else:
            high = mid
    growth = (low + high) / 2
    return (
        growth
        if math.isclose(residual(growth), 0, abs_tol=max(1e-8, abs(target) * 1e-7))
        else None
    )


def _recovery_market_hurdles(args):
    from .valuation import recovery_required_margin

    implied_sales = _implied_recovery_sales(args)
    options = []
    for growth in (0, 5, 10):
        target = recovery_required_margin(
            args.model_copy(update={"growth_pct": growth})
        )
        options.append(
            f"연 {growth}% → "
            + (f"{target:.2f}%" if target is not None else "유효 해 미확인")
        )
    notes = [
        "지연 회복으로 종가를 설명할 5년 차 FCF 마진 · "
        + " / ".join(options)
        + ". 매출 성장률별 계산이며 WACC와 영구성장률을 고정했습니다."
    ]
    if implied_sales is not None:
        notes.append(
            f"반대로 5년 차 FCF 마진을 직전 TTM의 {args.target_margin_pct:.2f}%로 고정하면 "
            f"종가를 설명할 연매출 성장률은 {implied_sales:.2f}%입니다. "
            "정상화 FCFF의 내재 성장률과는 역산 대상이 다릅니다."
        )
    else:
        notes.append(
            "직전 TTM 마진 고정 시 매출 성장률 −25%~50%에서 검산 가능한 단일 해를 찾지 못했습니다."
        )
    return notes


def _delayed_recovery(rows, prior, common, total, revenue, bar):
    from .valuation import ValuationRequest, value_scenario

    if not all(r["sales"] and r["sales"] > 0 for r in prior):
        return None, [
            "직전 TTM 매출 미확인 · 도달 마진을 근거로 설정할 수 없어 지연 회복 계산을 보류합니다."
        ]
    prior_margin = 100 * common["fcff"] / sum(r["sales"] for r in prior)
    start_margin = 100 * total / revenue
    # Match the existing base case's discount rate and horizon, while making sales
    # growth an independent assumption. FCFF growth and sales growth have different meanings.
    fields = {key: value for key, value in common.items() if key != "fcff"}
    try:
        args = ValuationRequest(
            method="fcff_recovery",
            revenue=revenue,
            growth_pct=5,
            starting_margin_pct=start_margin,
            target_margin_pct=prior_margin,
            price=bar["close"] if bar else None,
            **fields,
        )
    except ValueError:
        return None, [
            "직전 TTM 마진 또는 최근 매출이 회복 모형의 입력 범위를 벗어나 계산을 보류합니다."
        ]
    payload = value_scenario(args)
    if payload["status"] != "ready":
        return None, [payload["summary"]]
    payload.update(
        title="지연 회복 · 매출과 마진 분리",
        inputs=args.model_dump(exclude_none=True),
        source=f"SEC {rows[-1]['end']} 및 {prior[-1]['end']} TTM · 관측 FCF 마진과 가상 회복 경로",
    )
    first_margin = start_margin + (prior_margin - start_margin) / args.years
    assert args.growth_pct is not None
    first_sales = revenue * (1 + args.growth_pct / 100)
    first_cash = first_sales * first_margin / 100
    notes = [
        (
            f"지연 회복 가정 · 매출은 연 5.00% 성장, FCF 마진은 {start_margin:z.2f}%에서 직전 TTM의 {prior_margin:z.2f}%까지 5년에 걸쳐 선형 회복. "
            f"FCF를 FCFF 대용치로 쓰면 {payload['rows'][0]['perShare']:.2f} USD/주입니다."
        ),
        (
            "즉시 회복은 시작 FCFF와 그 성장률을 바꿉니다. 지연 회복은 적자 구간을 할인하고 매출 성장률과 도달 마진을 분리합니다. "
            "두 가정은 전망이 아니며 회복 속도와 장기 마진이 달라지면 결과가 바뀝니다."
        ),
        (
            f"1년 차 점검 기준 · TTM 매출 {millions(first_sales)}백만 USD, "
            f"FCF 마진 {first_margin:z.2f}%, FCF {millions(first_cash)}백만 USD입니다. "
            "다음 공시부터 같은 정의의 최신 TTM을 갱신해 경로와 비교합니다. "
            "1년 차까지 매출이나 FCF가 이 기준에 못 미치면 기준 회복 전망을 보류하고 "
            "매출 성장률 또는 도달 마진을 낮춰 다시 평가합니다."
        ),
    ]
    if bar:
        notes[2:2] = _recovery_market_hurdles(args)
    return payload, notes


def _basis_note(basis, diluted, period, cutoff):
    if not basis:
        return (
            f"{period} 종료 분기 희석 가중평균 {millions(diluted)}백만 주를 가치평가 분모의 대용으로 사용했습니다. "
            "특정일 발행유통 보통주 수를 확인하지 못했습니다."
        )
    tag = {
        "cover": "SEC 표지 보통주 합계",
        "coverClassSum": "SEC 표지 같은 날 보통주 종류별 합산",
        "balanceSheet": "SEC 재무제표 보통주 합계",
    }[basis["basis"]]
    classes = []
    for index, (member, amount) in enumerate(basis.get("classes", {}).items(), 1):
        match = re.search(
            r"Class([A-Z0-9]+?)(?:Common|Stock|Ordinary|Shares|Member)", member
        )
        label = f"클래스 {match[1]}" if match else f"보통주 종류 {index}"
        classes.append(f"{label} {amount:,}주")
    detail = " · " + " + ".join(classes) if classes else ""
    return (
        f"가치평가 주식 수 · {basis['asOf']} {tag} {basis['shares']:,}주{detail}. "
        f"[SEC 제출 {basis['filed']}]({basis['url']})"
        + (f" · 종가 기준일 {cutoff}까지 확인된 제출." if cutoff else ".")
        + " EPS와 주식보상 희석 대조에는 공시의 희석 가중평균을 별도로 사용합니다."
    )


def _sbc_value_sensitivity(args, estimate, periods):
    from .valuation import ValuationRequest, value_scenario

    if not all(row.get("sbc") is not None and row["sbc"] >= 0 for row in periods):
        return "같은 출발 기간의 주식보상 공시가 부족해 경제적 비용을 반영한 별도 민감도를 보류합니다."
    sbc = sum(row["sbc"] for row in periods)
    if not sbc:
        return "시작 기간의 확인된 주식보상은 0이므로 주식보상 비용을 반영한 별도 민감도와 기준값이 같습니다."
    after = args.fcff - sbc
    if after <= 0:
        return (
            f"주식보상 경제적 비용 가정 · 같은 출발 기간의 {millions(sbc)}백만 USD를 한 번 반영하면 "
            f"FCFF 대용치 {millions(after)}백만 USD로 양수 성장 모형을 적용할 수 없습니다."
        )
    alternative = value_scenario(
        ValuationRequest(**{**args.model_dump(), "fcff": after})
    )
    if alternative["status"] != "ready":
        return "주식보상 경제적 비용 대안에 기존 할인·성장 가정을 적용할 수 없습니다."
    output = alternative["rows"][0]["value"]
    return (
        f"주식보상 경제적 비용 민감도 · 시작 기간 {periods[0]['start']}~{periods[-1]['end']}의 "
        f"{millions(sbc)}백만 USD를 미래 현금 대용치의 경제적 비용으로 한 번 차감하면 "
        f"초기 FCFF {millions(after)}백만 USD, 주당 가치 {output:.2f} USD "
        f"(기준 대비 {output - estimate['value']:+z.2f} USD/주)입니다. "
        "이 대안은 동일한 주식 수를 유지합니다. 표준 FCF나 실현 현금을 바꾸지 않으며 같은 비용의 희석을 추가 적용하지 않습니다."
    )


def scenarios(c, bar, *, highlights=None):
    if highlights is None:
        highlights = []
    from .valuation import ValuationRequest, value_scenario

    rows = c["rows"][-4:]
    prior = c["rows"][-8:-4]
    share_basis = c.get("share_basis")
    valuation_shares = share_basis["shares"] if share_basis else c.get("shares")
    if not continuous(rows) or not all(r["sales"] and r["sales"] > 0 for r in rows):
        return [], ["연속 4분기 또는 매출 부족 · 평가 보류"]
    total = sum(r["fcf"] for r in rows)
    revenue = sum(r["sales"] for r in rows)
    notes = [
        f"{c['symbol']} {rows[-1]['end']} TTM FCF {millions(total)}백만 USD · 마진 {100 * total / revenue:z.2f}%."
    ]
    highlights.append(notes[0])
    notes.append(
        f"회계 범위 {rows[0]['start']}~{rows[-1]['end']} · 마지막 반영 제출일 {max(r['filed'] for r in rows)}."
        + _filing_refs(rows)
    )
    if total <= 0:
        notes.append(
            "비양수 FCF에서 성장률 역산은 불가능합니다. 정상화 여부가 핵심이며 현재 저평가로 단정할 수 없습니다."
        )
    if (
        c["stale"]
        or "충돌" in c["audit"].values()
        or not valuation_shares
        or c["debt"] is None
        or c["cash"] is None
    ):
        return [], notes + [
            "공시 시차·충돌 또는 부채/현금/주식 수 미확인으로 계산 보류"
        ]
    base = total
    if total <= 0:
        if continuous(prior) and duration(prior[-1]["end"], rows[0]["start"]) == 2:
            base = sum(r["fcf"] for r in prior)
        if base > 0:
            notes.append(
                f"정상화 가정 · 직전 비교 TTM({prior[-1]['end']}) FCF {millions(base)}백만 USD로 즉시 회복."
            )
        else:
            return [], notes + [
                "직전 연속 4개 분기의 양수 FCF 미확인 · 정상화 수준과 도달 시점을 추정하지 않아 가치 계산을 보류합니다."
            ]
    if total <= 0:
        highlights.append(
            f"현재 FCF로는 역산할 수 없어 {millions(base)}백만 USD로 정상화한 가정입니다."
        )
    debt = c["debt"] + (c["short"] or 0) - c["cash"]
    notes.append(
        f"순부채(백만 USD) = 장기부채(유동 포함) {millions(c['debt'])} + 단기차입 {millions(c['short'])} − 현금 {millions(c['cash'])} = {millions(debt)}."
    )
    notes.append(
        _basis_note(
            share_basis,
            c.get("shares"),
            rows[-1]["end"],
            bar.get("time") if bar else None,
        )
    )
    notes.append(
        "모형 가정 · 세후 순이자 조정 0으로 FCF를 FCFF 대용으로 사용. 리스부채·비지배지분은 별도 미반영. 주식보상은 현금 유입이 아니며 추가 희석 위험이 있습니다."
    )
    notes.append(
        "리스와 일회성 비용 · 금융리스 원금 현금지급은 표준 FCF 차감과 구분합니다. 리스부채를 별도 반영할 때 같은 "
        "리스 원금을 현금흐름에도 중복 차감하지 않습니다. 벌금·합의금·복구비는 실제 지급과 FCF 포함 여부가 확인되기 전까지 가치평가에 자동 가감하지 않습니다."
    )
    if c["short"] is None:
        notes.append("단기차입이 별도로 확인되지 않아 순부채 산식에서 제외했습니다.")
    common = {
        "fcff": base,
        "shares": valuation_shares,
        "net_debt": debt,
        "years": 5,
        "terminal_growth_pct": 2,
        "discount_pct": 10,
    }
    models = []
    source = (
        f"{c['symbol']} SEC {rows[-1]['end']} · "
        + ("정상화 " if total <= 0 else "TTM ")
        + "FCF 대용 · 가상 할인율·성장률"
    )
    for title, growth in (("약세", -5), ("기준", 5), ("강세", 15)):
        args = ValuationRequest(
            method="fcff_dcf",
            growth_pct=growth,
            price=bar["close"] if bar else None,
            **common,
        )
        payload = value_scenario(args)
        if payload["status"] != "ready":
            continue
        models.append(
            dict(
                payload,
                title=title + " · FCFF 대용",
                inputs=args.model_dump(exclude_none=True),
                source=source,
            )
        )
        value = payload["rows"][0]["value"]
        notes.append(
            f"초기 {title} · 5년 성장 {growth}% / WACC 10% / 영구 2% → {value:.2f} USD/주"
            + (f" ({100 * (value / bar['close'] - 1):+z.1f}% vs 종가)" if bar else "")
        )
        if title == "기준":
            estimate = payload["rows"][0]
            notes.append(
                _sbc_value_sensitivity(args, estimate, prior if total <= 0 else rows)
            )
            if estimate["enterpriseValue"] > 0:
                terminal_weight = (
                    100 * estimate["terminalPV"] / estimate["enterpriseValue"]
                )
                notes.append(
                    f"기준 기업가치의 {terminal_weight:.1f}%가 잔존가치 현재가치입니다. "
                    "장기 성장률이나 할인율 차이가 크면 시작 FCF가 같아도 결론이 바뀝니다."
                )
                if bar:
                    target_ev = bar["close"] * valuation_shares + debt
                    if target_ev > 0:
                        required = target_ev * base / estimate["enterpriseValue"]
                        notes.append(
                            f"기준 가정에서 종가를 설명할 출발 FCFF {millions(required)}백만 USD · "
                            f"TTM 매출 대비 요구 마진 {100 * required / revenue:z.2f}%. "
                            "다음 실적에서 현금이 개선돼도 지속 가능한 출발 FCFF가 이보다 작으면 기준 가정에서 저평가 가설은 기각합니다. "
                            "반대로 이를 넘고 희석·순부채가 그대로라면 가격 대비 상승 여지가 생깁니다."
                        )
                    else:
                        notes.append(
                            "순현금을 반영한 시장 내재 기업가치가 비양수여서 양수 출발 FCFF의 요구 마진을 산출하지 않습니다."
                        )
    if models:
        prices = " · ".join(
            f"{m['title'].split()[0]} {m['rows'][0]['value']:.2f}" for m in models
        )
        highlights.append(f"가상 주당가치(USD) · {prices} (WACC 10%, 영구성장률 2%).")
    if bar:
        reverse = value_scenario(
            ValuationRequest(method="reverse_dcf", price=bar["close"], **common)
        )
        notes.append(
            ("정상화 가정에 한한 내재 CAGR · " if total <= 0 else "")
            + reverse["summary"]
            + " (5년, WACC 10%, 영구 2%)."
        )
        highlights.append(notes[-1])
        middle = next((m for m in models if m["title"].startswith("기준")), None)
        if middle:
            mid = middle["rows"][0]["value"]
            notes.insert(
                0,
                f"{c['symbol']} · "
                + ("회복 가정에서도 " if total <= 0 else "")
                + f"기준 가치 {mid:.2f} USD/주는 종가 {bar['close']:.2f} USD보다 "
                + (
                    "낮습니다."
                    if mid < bar["close"]
                    else "높습니다."
                    if mid > bar["close"]
                    else "같습니다."
                ),
            )
            highlights.insert(
                0, notes[0] + f" (종가 기준일 {bar.get('time', '미확인')})"
            )
            bearish, bullish = (
                each["rows"][0]["value"] if each else None
                for each in (
                    next((m for m in models if m["title"].startswith("약세")), None),
                    next((m for m in models if m["title"].startswith("강세")), None),
                )
            )
            if bearish is not None and bullish is not None:
                if bullish < bar["close"]:
                    notes.append(
                        "같은 할인율에서 강세 경로도 종가를 설명하지 못합니다."
                    )
                elif bearish > bar["close"]:
                    notes.append(
                        "같은 할인율에서 약세 경로도 종가를 웃돌지만 가정 검증이 필요합니다."
                    )
                elif mid < bar["close"]:
                    notes.append(
                        "종가를 설명하려면 기준보다 높은 성장이나 다른 할인율 가정이 필요합니다."
                    )
    if total <= 0:
        delayed, recovery_notes = _delayed_recovery(
            rows, prior, common, total, revenue, bar
        )
        notes.extend(recovery_notes)
        if delayed:
            models.append(delayed)
            highlights.append(recovery_notes[0])
    notes.append(
        "다음 실적 전환 기준 · 갱신 TTM의 전년 대비 Δ영업현금이 Δ현금 설비투자를 밑돌면 FCF 개선이 확인되지 않습니다. "
        "매입채무 유입을 제외해도 현금이 늘어나는지, 분기 희석 주식 수가 동기 대비 늘었는지 함께 점검합니다."
    )
    return models, notes


def quality_notes(c):
    rows = c["rows"]
    current = rows[-4:]
    previous = rows[-8:-4]
    if not continuous(current):
        return ["영업현금의 최근 4분기 확인 불가"]
    notes = []
    comparable = (
        continuous(previous) and duration(previous[-1]["end"], current[0]["start"]) == 2
    )
    current_cfo = sum(row["cfo"] for row in current)
    current_capex = sum(row["capex"] for row in current)
    wc_current = _selected_working_capital(current)
    if comparable:
        cfo = current_cfo - sum(row["cfo"] for row in previous)
        capex = current_capex - sum(row["capex"] for row in previous)
        notes.append(
            f"직전 TTM 대비 (USD 백만) · 영업현금 변화 {millions(cfo)} − 현금 설비투자 변화 {millions(capex)} "
            f"= FCF 변화 {millions(cfo - capex)}." + _filing_refs(previous + current)
        )
        if cfo < 0 < capex:
            notes.append(
                f"FCF 감소액 분해 · 영업현금 감소 {100 * cfo / (cfo - capex):.1f}%, 설비투자 증가 {100 * capex / (capex - cfo):.1f}%. 산술 기여도로 사업별 인과관계는 알 수 없습니다."
            )
        wc_previous = _selected_working_capital(previous)
        if wc_current is not None and wc_previous is not None:
            wc_delta = wc_current - wc_previous
            core_delta = cfo - wc_delta
            notes.append(
                f"운전자본 대안 · 재고·채권·채무 3개 항목 기여 변화 {millions(wc_delta)}백만 USD를 제거하면 "
                f"영업현금 변화는 {millions(core_delta)}백만 USD입니다. "
                f"같은 기준의 FCF 변화는 {millions(core_delta - capex)}백만 USD입니다. "
                "세 항목만 고정한 진단이며 회계상 조정 FCF는 아닙니다."
            )
            if cfo > 0 >= core_delta:
                notes.append(
                    "이번 영업현금 성장은 세 운전자본 항목을 빼면 사라집니다. "
                    "다음 TTM에서 이 항목 제거 후 Δ영업현금이 0 이하이면 영업 회복을 확인하지 못한 것으로 봅니다."
                )
    movements = []
    for key, label, sign in _WORKING_CAPITAL:
        if any(row.get(key) is None for row in current):
            continue
        effect = sign * sum(row[key] for row in current)
        detail = f"{label} {millions(effect)}"
        if comparable and all(row.get(key) is not None for row in previous):
            detail += f" (전년 대비 {millions(effect - sign * sum(row[key] for row in previous))})"
        movements.append(detail)
    if movements:
        notes.append(
            "선택 운전자본의 TTM 현금 기여 (USD 백만, + 유입) · "
            + ", ".join(movements)
            + ". 전체 운전자본 합계와 구분합니다."
        )
        notes.append(
            "매입채무 유입은 결제 시 반전될 수 있습니다. "
            "다음 분기 재고·채권 회수와 지급 이후에도 현금이 유지되는지 확인합니다."
        )
    else:
        notes.append("운전자본 세부 공시 미확인 · 현금 변화의 원인 분리 보류.")
    if all(row.get("sbc") is not None for row in current):
        sbc = sum(row["sbc"] for row in current)
        notes.append(
            f"TTM 주식보상 {millions(sbc)}백만 USD. 비현금 조정이므로 현금 유입으로 보지 않고 "
            "영업현금에 이미 반영된 금액을 다시 더하지 않습니다. 희석 가정은 별도로 점검합니다."
        )
    if c.get("shares") and c.get("prior_shares"):
        delta = 100 * (c["shares"] / c["prior_shares"] - 1)
        notes.append(
            f"{current[-1]['end']} 분기 희석 가중평균 주식 수의 전년 동기 변화 {delta:+z.2f}%. "
            f"동일 주주가치에서 이 변화만으로 주당가치는 {100 * (c['prior_shares'] / c['shares'] - 1):+z.2f}% 달라집니다. "
            "주식보상 외에 발행·매입도 영향을 주므로 항목별 공시를 확인합니다."
            + _filing_refs([], extra=c.get("share_links", []))
        )
    elif c.get("shares"):
        notes.append(
            "전년 동기 희석 주식 수 미확인 · 주식보상 비용만으로 실제 희석률을 추정하지 않습니다."
        )
    if all(
        row.get("lease_principal") is not None and row["lease_principal"] >= 0
        for row in current
    ):
        principal = sum(row["lease_principal"] for row in current)
        notes.append(
            f"TTM 금융리스 원금 현금지급 {millions(principal)}백만 USD. "
            f"재무활동 원금 현금지급까지 별도로 뺀 기간 현금잉여는 {millions(current_cfo - current_capex - principal)}백만 USD입니다. "
            "표준 FCF, 리스 조정 FCFF 또는 기업가치 산식에는 이 값을 대입하지 않습니다."
        )
    else:
        notes.append(
            "금융리스 원금의 TTM 공시를 모두 확보하지 못했습니다. 리스 전환으로 현금 설비투자가 줄었는지는 미확인입니다."
        )
    return notes


def rank_peers(symbols, company, cutoff, fetch):
    """Restrict proposed operating peers to companies with domestic quarterly reporting."""
    ids = {s["ticker"]: s["cik"] for s in sec_symbols()}
    ranked = []
    for symbol in symbols:
        if symbol not in ids:
            continue
        try:
            info = fetch(
                read_sec_json,
                "https://data.sec.gov/submissions/CIK" + ids[symbol] + ".json",
            )
            recent = info["filings"]["recent"]
            if not any(
                form == "10-Q" and 0 < duration(day, cutoff) < 280
                for form, day in zip(recent["form"], recent["filingDate"], strict=True)
            ):
                continue
            sector = str(info.get("sic") or "")
            own = str(company["sector"] or "")
            score = (
                4
                if own == sector and own
                else 2
                if sector and sector[:2] == own[:2]
                else 0
            )
            ranked.append((symbol, score))
        except (KeyError, ValueError, ResearchCanvasDataError):
            continue
    return [s for s, _ in sorted(ranked, key=lambda item: -item[1])]
