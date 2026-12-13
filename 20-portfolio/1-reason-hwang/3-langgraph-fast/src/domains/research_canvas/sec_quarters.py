"""Read issuer-reported standalone quarters from SEC filings."""

import asyncio
import itertools
import os
import re
from datetime import date, datetime, timedelta
from urllib.parse import urlsplit

from lxml import etree, html

from .data import (
    USD,
    ResearchCanvasDataError,
    _duration_matches,
    _filing_url,
    _period_facts,
    _sec_payload,
    read_sec,
    read_sec_json,
    read_source,
    sec_symbols,
)
from .sec_revenue import reported_revenue

_SEC_DATA = "https://data.sec.gov"
_FORMS = {"10-K", "10-K/A", "10-Q", "10-Q/A", "8-K", "8-K/A"}
_ISSUER_DOCUMENT = re.compile(r"^[a-zA-Z0-9_][a-zA-Z0-9._-]*\.html?$")


def _filings(cik: str, through: date | None) -> list[dict]:
    recent = read_sec_json(f"{_SEC_DATA}/submissions/CIK{cik}.json").get("filings", {}).get("recent", {})
    entries = []
    for form, accession, period_end, filed, primary, items in zip(
        *(recent.get(key, []) for key in ("form", "accessionNumber", "reportDate", "filingDate", "primaryDocument", "items"))
    ):
        if form not in _FORMS or not _filing_url(cik, accession):
            continue
        try:
            period_end, filed = date.fromisoformat(period_end), date.fromisoformat(filed)
        except (ValueError, TypeError):
            continue
        if period_end <= filed and (through is None or filed <= through):
            entries.append({"form": form, "accession": accession, "end": period_end, "filed": filed, "primary": primary, "items": items})
    return sorted(entries, key=lambda entry: entry["filed"], reverse=True)


def _parse_html(source: str):
    try:
        return html.fromstring(source.encode(), parser=html.HTMLParser(encoding="utf-8"))
    except (ValueError, etree.ParserError):
        return None


def _exhibit(base: str, primary: str) -> str | None:
    if not _ISSUER_DOCUMENT.fullmatch(primary or ""):
        return None
    filing = _parse_html(read_source(f"{base}/{primary}", sec=True, max_bytes=1024 * 1024))
    if filing is None:
        return None
    for row in filing.xpath("//tr"):
        cells = row.xpath("./td|./th")
        if not cells or not any(re.fullmatch(r"99\.1", cell.text_content().strip()) for cell in cells):
            continue
        for link in row.xpath(".//a[@href]"):
            href = link.get("href")
            # Resolve only a sibling document of this exact SEC accession.
            filename = href.removeprefix(urlsplit(base).path + "/")
            if _ISSUER_DOCUMENT.fullmatch(filename):
                return f"{base}/{filename}"
    return None


def _text(element) -> str:
    return " ".join(element.text_content().split())


def _statement_quarter(source: str, end: date, metric: str) -> float | None:
    """Require a period-matched consolidated income statement and an explicit unit."""
    document = _parse_html(source)
    if document is None:
        return None
    for table in document.xpath("//table"):
        # Period headings of this format are in column order with the current quarter first.
        rows = [row for row in table.xpath("./tr|./thead/tr|./tbody/tr") if _text(row)]
        if len(rows) < 3 or not _text(rows[0]).casefold().startswith("three months ended"):
            continue
        dates = rows[1].xpath("./td[normalize-space()]|./th[normalize-space()]")
        if not dates:
            continue
        try:
            printed_end = datetime.strptime(re.sub(r",\s*", ", ", _text(dates[0])), "%B %d, %Y").date()
        except ValueError:
            continue
        if printed_end != end:
            continue
        # The nearest statement heading and unit line immediately precede the table.
        header = " ".join(_text(node) for node in table.xpath(
            "./preceding::*[self::div or self::p][normalize-space()][position() <= 6]"
        )).casefold()
        if not re.search(r"consolidated statements? of (operations|income|earnings)\b", header):
            continue
        if not re.search(r"(?:\bin millions\b|\bin \$ millions\b)", header) or "per-share" not in header:
            continue
        eps_section = False
        for row in rows[2:]:
            cells = [_text(cell) for cell in row.xpath("./td|./th")]
            if not cells:
                continue
            label = cells[0].casefold().rstrip(":")
            if label == "earnings per share":
                eps_section = True
                continue
            expected = (metric == "netIncome" and label == "net income") or (
                metric == "dilutedEps" and eps_section and label == "diluted"
            )
            if not expected:
                continue
            # Keep empty cells so a missing current amount cannot consume a comparison column.
            value = cells[2] if len(cells) > 2 and cells[1] == "$" else ""
            if re.fullmatch(r"(?:-?\d[\d,]*(?:\.\d+)?|\(\d[\d,]*(?:\.\d+)?\))", value):
                value = value.replace(",", "").replace("(", "-").replace(")", "")
                return float(value) * (1_000_000 if metric == "netIncome" else 1)
            break
    return None


def _earnings_quarter(cik: str, filings: list[dict], annual: dict, metric: str) -> dict | None:
    end = annual["end"]
    prior = next((
        filing for filing in filings
        if filing["form"].startswith("10-Q")
        and _duration_matches(filing["end"], end, False)
    ), None)
    if prior is None:
        return None
    for filing in filings:
        if (
            not filing["form"].startswith("8-K")
            or "2.02" not in (filing["items"] or "").split(",")
            or not end <= filing["filed"] <= annual["filed"] + timedelta(days=3)
            or abs((annual["filed"] - filing["filed"]).days) > 14
        ):
            continue
        accession = filing["accession"]
        base = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession.replace('-', '')}"
        try:
            url = _exhibit(base, filing["primary"])
            if url is None:
                continue
            source = read_source(url, sec=True, max_bytes=4 * 1024 * 1024)
        except ResearchCanvasDataError:
            continue
        value = _statement_quarter(source, end, metric)
        if value is not None:
            return {
                "metric": metric,
                "value": value,
                "unit": USD[metric],
                "form": filing["form"],
                "periodStart": (prior["end"] + timedelta(days=1)).isoformat(),
                "periodEnd": end.isoformat(),
                "filed": filing["filed"].isoformat(),
                "accession": accession,
                "filingUrl": url,
                "quarterlySource": "secEarningsExhibit",
            }
    return None


def _calendar_filing(cik, report):
    return {
        "periodEnd": report["end"].isoformat(),
        "filed": report["filed"].isoformat(),
        "form": report["form"],
        "accession": report["accession"],
        "filingUrl": _filing_url(cik, report["accession"]),
    }


def _public_quarters(ticker: str, metric: str, count: int, through: date | None) -> dict:
    company = next((company for company in sec_symbols() if company["ticker"] == ticker), None)
    if company is None:
        raise ResearchCanvasDataError("SEC에 등록된 종목을 찾을 수 없습니다.", 404)
    cik = company["cik"]
    facts = read_sec_json(f"{_SEC_DATA}/api/xbrl/companyfacts/CIK{cik}.json").get("facts", {}).get("us-gaap", {})
    try:
        filings = _filings(cik, through)
    except ResearchCanvasDataError:
        filings = []
    ends = sorted({filing["end"] for filing in filings if filing["form"].startswith(("10-K", "10-Q"))}, reverse=True)
    if metric == "revenue":
        rows = reported_revenue(cik, facts, filings, through)[:count + 4]
        if not rows:
            raise ResearchCanvasDataError("SEC 제출 이력과 일치하는 분기 매출을 찾지 못했습니다.", 404)
        return {
            **_sec_payload(ticker, cik, "SEC EDGAR Company Facts", rows, []),
            "submissionsUrl": f"{_SEC_DATA}/submissions/CIK{cik}.json",
            "quarterlyFilings": [
                _calendar_filing(cik, item)
                for item in filings if item["form"].startswith(("10-Q", "10-K")) and item["end"] in ends[:count]
            ],
        }
    rows = _period_facts(facts, through=through, quarter_limit=max(8, count))
    submitted = {(f["accession"], f["form"], f["filed"].isoformat()) for f in filings}
    rows = [
        row for row in rows if _filing_url(cik, row["accession"])
        and row["filed"] >= row["periodEnd"]
        and (not submitted or (row["accession"], row["form"], row["filed"]) in submitted)
    ]
    reported = {row["periodEnd"] for row in rows if row["metric"] == metric}
    usd_fiscal_years = {
        (fact.get("accn"), fact.get("end"))
        for tag, unit in (("NetIncomeLoss", "USD"), ("EarningsPerShareDiluted", "USD/shares"))
        for fact in facts.get(tag, {}).get("units", {}).get(unit, [])
        if fact.get("form") in {"10-K", "10-K/A"}
    }
    exhibits, filing_periods = [], []
    for end in ends[:count]:
        reports = [f for f in filings if f["end"] == end and f["form"].startswith(("10-K", "10-Q"))]
        original = next((f for f in reports if not f["form"].endswith("/A")), reports[0])
        calendar = _calendar_filing(cik, original)
        calendar["amendments"] = [_calendar_filing(cik, f) for f in reports if f is not original and f["form"].endswith("/A")]
        filing_periods.append(calendar)
        # A later 10-K/A may only amend disclosures. Anchor the earnings window to the original filing.
        annual = next((f for f in reversed(reports) if (f["accession"], end.isoformat()) in usd_fiscal_years), None)
        if annual and end.isoformat() not in reported:
            if (row := _earnings_quarter(cik, filings, annual, metric)) is not None:
                exhibits.append(row)
    if not rows and not exhibits:
        raise ResearchCanvasDataError("비교할 US GAAP 분기 실적 데이터가 없습니다.", 404)
    # The filing calendar identifies gaps independently of the requested financial concept.
    payload = _sec_payload(ticker, cik, "SEC EDGAR", rows, []) if rows else {
        "ticker": ticker, "source": "SEC EDGAR", "status": "ready", "rows": [],
    }
    if filing_periods:
        payload["submissionsUrl"] = f"{_SEC_DATA}/submissions/CIK{cik}.json"
    payload["quarterlyFilings"] = filing_periods
    payload["rows"] = sorted([*payload["rows"], *exhibits], key=lambda row: row["periodEnd"], reverse=True)
    latest = payload["rows"][0]
    payload.update(asOf=latest["periodEnd"], sourceUrl=latest["filingUrl"])
    return payload


async def read_sec_quarters(ticker: str, metric: str, count: int, through: date | None = None) -> dict:
    ticker = ticker.upper().replace(".", "-")
    if os.getenv("SEC_USER_AGENT", "").strip():
        try:
            return await asyncio.to_thread(_public_quarters, ticker, metric, count, through)
        except ResearchCanvasDataError:
            pass
    snapshot = await read_sec(ticker)
    if metric == "revenue":
        return {**snapshot, "freshnessNote": "SEC 제출 이력 대조에 실패해 최신 공개 분기 여부를 확인하지 못했습니다."}
    return snapshot


def reconcile_eps(ticker: str, fiscal_year: int | None = None) -> dict:
    """Compare a reported annual diluted figure with standalone releases, never a residual."""
    company = next((s for s in sec_symbols() if s["ticker"] == ticker), None)
    if not company:
        raise ResearchCanvasDataError("SEC 발행사 미확인")
    cik = company["cik"]
    facts = read_sec_json(f"{_SEC_DATA}/api/xbrl/companyfacts/CIK{cik}.json")["facts"][
        "us-gaap"
    ]
    filings = _filings(cik, date.today())
    annuals = {f["accession"]: f for f in filings if f["form"] in {"10-K", "10-K/A"}}
    candidates = []
    for fact in (
        facts.get("EarningsPerShareDiluted", {}).get("units", {}).get("USD/shares", [])
    ):
        filing = annuals.get(fact["accn"])
        if (
            not filing
            or filing["end"].isoformat() != fact["end"]
            or filing["filed"].isoformat() != fact["filed"]
        ):
            continue
        if fiscal_year and fact["fy"] != fiscal_year:
            continue
        if _duration_matches(date.fromisoformat(fact["start"]), filing["end"], True):
            candidates.append(fact)
    if not candidates:
        raise ResearchCanvasDataError("연간 희석 EPS 미확인")
    annual = max(candidates, key=lambda r: (r["end"], r["filed"]))
    year_end = date.fromisoformat(annual["end"])
    rows = _period_facts(facts, through=date.today(), quarter_limit=24)
    quarters = [
        {**r, "filingUrl": _filing_url(cik, r["accession"])}
        for r in rows
        if r["metric"] == "dilutedEps"
        and annual["start"] <= r["periodStart"]
        and r["periodEnd"] <= annual["end"]
        and _filing_url(cik, r["accession"])
    ]
    if not any(r["periodEnd"] == annual["end"] for r in quarters):
        original = next(
            (f for f in filings if f["form"] == "10-K" and f["end"] == year_end), None
        )
        if original and (q4 := _earnings_quarter(cik, filings, original, "dilutedEps")):
            quarters.append(q4)
    return eps_comparison(annual, quarters, cik)


def eps_comparison(annual, quarters, cik):
    quarters = sorted(quarters, key=lambda r: r["periodEnd"])
    table = [
        [
            "연간",
            annual["start"],
            annual["end"],
            annual["filed"],
            str(annual["val"]),
            [_filing_url(cik, annual["accn"])],
        ]
    ]
    for r in quarters:
        table.append(
            [
                r["form"],
                r["periodStart"],
                r["periodEnd"],
                r["filed"],
                str(r["value"]),
                [r["filingUrl"]],
            ]
        )
    complete = (
        len(quarters) == 4
        and quarters[0]["periodStart"] == annual["start"]
        and quarters[-1]["periodEnd"] == annual["end"]
        and all(r["unit"] == USD["dilutedEps"] for r in quarters)
        and all(
            date.fromisoformat(b["periodStart"]) - date.fromisoformat(a["periodEnd"])
            == timedelta(days=1)
            for a, b in itertools.pairwise(quarters)
        )
    )
    message = f"{annual['end']} 연간 희석 EPS {annual['val']:.2f} USD/주. "
    if complete:
        total = sum(r["value"] for r in quarters)
        gap = round(annual["val"] - total, 8)
        message += f"독립 분기 합계 {total:.2f} USD/주 · 연간 − 합계 {gap:+.2f} USD/주."
    else:
        message += "동일 회계연도의 연속된 독립 4분기 미확인 · 합산 보류."
    return {
        "title": "연간·분기 희석 EPS 대조","complete":complete,
        "headers": ["구분", "시작일", "종료일", "제출일", "USD/주", "공시"],
        "rows": table,
        "notes": [
            message,
            "기간별 가중평균 희석 주식 수와 반올림, 분할 소급조정 때문에 분기 합과 연간 값은 다를 수 있습니다. 연간에서 9개월 EPS를 차감하지 않습니다. 연간 지표에는 연간 공시값을 우선합니다.",
        ],
        "sources": [],
        "models": [],
    }
