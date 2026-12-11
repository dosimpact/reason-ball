"""Read original SEC filings and expose report-scoped excerpts and financial facts."""

import asyncio
import math
import os
import re
from datetime import date, timedelta
from hashlib import sha256
from typing import Any

from lxml import etree, html

from domains.research_canvas.data import (
    SEC_METRICS,
    ResearchCanvasDataError,
    _duration_matches,
    _filing_url,
    _segment_revenue,
    read_sec_json,
    read_source,
    sec_symbols,
)
from domains.sec_chat.source import FilingSourceClient
from domains.sec_ixbrl.extractor import extract
from domains.tenk.sec_client import SecClient, SecReadError
from domains.tenk.segmenter import ITEM_HEADER_RE

_FORMS = {"10-Q", "10-K", "8-K", "10-Q/A", "10-K/A", "8-K/A"}
_SEC_DATA = "https://data.sec.gov/submissions"
_USD = "{http://www.xbrl.org/2003/iso4217}USD"
_GAAP = "{http://fasb.org/us-gaap/"
_DOC_NAME = re.compile(r"[\w.-]+\.html?", re.ASCII)
_TOPICS = {
    "managementDiscussion": r"results of operations|financial highlights|increased|decreased|grew|declined",
    "segments": r"(?:reportable|operating|business) segments?|segment (?:results|revenue|income|profit|loss|performance)|segment information",
    "operatingCashFlow": r"cash (?:provided by|used in|flows? from|from) (?:operating activities|operations)|operating cash flow",
    "materialDevelopments": r"data (?:incident|breach)|cybersecurity incident|class action|investigat(?:ion|ing)|litigation|restructuring|impairment|acquisition|regulatory action|material adverse|fire|tariffs?|export controls?|license requirements?",
}


def _record(row: dict, company: dict, *, public: bool = False) -> dict | None:
    cik = company["cik"]
    accession = row.get("accessionNumber" if public else "accessionNo")
    form = row.get("form" if public else "formType")
    primary = row.get("primaryDocument" if public else "primaryDoc") or ""
    index_url = _filing_url(cik, accession)
    if form not in _FORMS or not index_url:
        return None
    try:
        end = date.fromisoformat(row.get("reportDate") or "")
        filed = date.fromisoformat(row.get("filingDate") or "")
    except (ValueError, TypeError):
        return None
    if end > filed:
        return None
    return {
        "issuer": company["name"],
        "cik": cik,
        "accession": accession,
        "form": form,
        "reportDate": end.isoformat(),
        "filingDate": filed.isoformat(),
        "sourceUrl": index_url.rsplit("/", 1)[0] + "/" + primary
        if _DOC_NAME.fullmatch(primary)
        else index_url,
        "indexUrl": index_url,
    }


def _matches(filing: dict, form: str, report_date: str, year: int | None) -> bool:
    return (
        filing["form"] == form
        and (not report_date or filing["reportDate"] == report_date)
        and (year is None or abs(int(filing["reportDate"][:4]) - year) <= 1)
    )


async def _stored_filings(
    client: SecClient, ticker: str, form: str, report_date: str, year: int | None
) -> list[dict]:
    companies = await client.companies_by_ticker(ticker)
    company = next(
        (
            row
            for row in companies["items"]
            if row.get("ticker") == ticker
            and re.fullmatch(r"\d{10}", row.get("cik") or "")
        ),
        None,
    )
    if company is None:
        return []
    candidates = []
    since = report_date or (f"{year - 1:04d}-01-01" if year else "")
    for page in range(1, 6):
        result = await client.filings(company["cik"], page, form=form, since=since)
        candidates.extend(
            record
            for row in result["items"]
            if (record := _record(row, company))
            and _matches(record, form, report_date, year)
        )
        if (candidates and year is None) or not result["pagination"].get("hasNextPage"):
            break
    return candidates


def _public_records(
    payload: dict, company: dict, form: str, report_date: str, year: int | None
) -> list[dict]:
    fields = ("form", "accessionNumber", "reportDate", "filingDate", "primaryDocument")
    return [
        record
        for values in zip(*(payload.get(key, []) for key in fields))
        if (record := _record(dict(zip(fields, values)), company, public=True))
        and _matches(record, form, report_date, year)
    ]


def _public_filings(
    ticker: str, form: str, report_date: str, year: int | None
) -> list[dict]:
    company = next(
        (symbol for symbol in sec_symbols() if symbol["ticker"] == ticker), None
    )
    if company is None:
        return []
    data = read_sec_json(f"{_SEC_DATA}/CIK{company['cik']}.json").get("filings", {})
    records = _public_records(data.get("recent", {}), company, form, report_date, year)
    if (report_date or year) and not records:
        earliest = (
            date.fromisoformat(report_date) if report_date else date(year - 1, 1, 1)
        )
        latest = (
            earliest + timedelta(days=185) if report_date else date(year + 1, 12, 31)
        )
        for archive in data.get("files", []):
            name = archive.get("name", "")
            if (
                re.fullmatch(r"CIK\d{10}-submissions-\d+\.json", name)
                and archive.get("filingFrom", "") <= latest.isoformat()
                and archive.get("filingTo", "") >= earliest.isoformat()
            ):
                records.extend(
                    _public_records(
                        read_sec_json(f"{_SEC_DATA}/{name}"),
                        company,
                        form,
                        report_date,
                        year,
                    )
                )
    return records


async def _document(client: SecClient, filing: dict) -> tuple[str, bool | None]:
    try:
        return await client.content(filing["cik"], filing["accession"]), True
    except SecReadError as error:
        stored = False if error.status_code in {404, 409} else None
        return await asyncio.to_thread(read_source, filing["sourceUrl"], sec=True), stored


def _facts(source: str) -> list[dict]:
    try:
        return extract(source, sha256(source.encode()).hexdigest())["facts"]
    except (ValueError, LookupError, etree.LxmlError):
        return []


def _fiscal_focus(facts: list[dict], report_date: str) -> tuple[int | None, str | None]:
    dei = {}
    for fact in facts:
        if (
            not fact.get("dimensions")
            and (fact.get("period") or {}).get("endDate") == report_date
            and str(fact.get("conceptQName", "")).startswith(
                "{http://xbrl.sec.gov/dei/"
            )
        ):
            dei[fact.get("localName")] = fact.get("normalizedValue")
    year = str(dei.get("DocumentFiscalYearFocus", ""))
    period = dei.get("DocumentFiscalPeriodFocus")
    return (
        int(year) if re.fullmatch(r"\d{4}", year) else None,
        period if period in {"Q1", "Q2", "Q3", "Q4", "FY"} else None,
    )


def _metric_rows(facts: list[dict], filing: dict) -> list[dict]:
    if not filing["form"].startswith(("10-Q", "10-K")):
        return []
    annual = filing["form"].startswith("10-K")
    end = date.fromisoformat(filing["reportDate"])
    tags = {
        tag: metric
        for metric, concepts in SEC_METRICS.items()
        if metric != "dilutedEps"
        for tag in concepts
    }
    values: dict[tuple[str, str], dict[str, set[float]]] = {}
    for fact in facts:
        tag = fact.get("localName")
        unit = fact.get("unit") or {}
        if (
            tag not in tags
            or fact.get("dimensions")
            or fact.get("normalizationStatus") != "ok"
            or not str(fact.get("conceptQName", "")).startswith(_GAAP)
            or unit.get("numerator") != [_USD]
            or unit.get("denominator") != []
        ):
            continue
        period = fact.get("period") or {}
        try:
            start, finish = (
                date.fromisoformat(period[key]) for key in ("startDate", "endDate")
            )
            value = float(fact["normalizedValue"])
        except (KeyError, TypeError, ValueError):
            continue
        if (
            finish != end
            and not 350 <= (end - finish).days <= 380
            or not _duration_matches(start, finish, annual)
            or not math.isfinite(value)
        ):
            continue
        values.setdefault((start.isoformat(), finish.isoformat()), {}).setdefault(
            tag, set()
        ).add(value)
    rows = []
    for (start, finish), item in sorted(values.items(), key=lambda row: row[0][1]):
        row: dict[str, Any] = {
            "periodStart": start,
            "periodEnd": finish,
            "unit": "USD",
            "filingUrl": filing["sourceUrl"],
        }
        for metric, concepts in SEC_METRICS.items():
            for tag in concepts:
                numbers = item.get(tag, set())
                if len(numbers) == 1:
                    row[metric] = next(iter(numbers))
                    break
        if row.get("revenue") and "operatingIncome" in row:
            row["operatingMarginPct"] = 100 * row["operatingIncome"] / row["revenue"]
        if any(metric in row for metric in ("revenue", "operatingIncome", "netIncome")):
            rows.append(row)
    return rows


def _operating_cash_flow(facts: list[dict], filing: dict) -> list[dict]:
    """US GAAP cash flow on the statement's fiscal-YTD basis."""
    months = {"Q1": 3, "Q2": 6, "Q3": 9, "FY": 12}.get(filing["fiscalQuarter"])
    if months is None:
        return []
    end = date.fromisoformat(filing["reportDate"])
    values: dict[tuple[str, str], set[float]] = {}
    for fact in facts:
        unit = fact.get("unit") or {}
        if (
            fact.get("localName") != "NetCashProvidedByUsedInOperatingActivities"
            or fact.get("dimensions")
            or fact.get("normalizationStatus") != "ok"
            or not str(fact.get("conceptQName", "")).startswith(_GAAP)
            or unit.get("numerator") != [_USD]
            or unit.get("denominator") != []
        ):
            continue
        period = fact.get("period") or {}
        try:
            start, finish = (
                date.fromisoformat(period[key]) for key in ("startDate", "endDate")
            )
            value = float(fact["normalizedValue"])
        except (KeyError, TypeError, ValueError):
            continue
        if (
            (finish == end or 350 <= (end - finish).days <= 380)
            and abs((finish - start).days - months * 365.25 / 12) <= 15
            and math.isfinite(value)
        ):
            values.setdefault((start.isoformat(), finish.isoformat()), set()).add(value)
    return [
        {
            "periodStart": start,
            "periodEnd": finish,
            "unit": "USD",
            "series": "fiscalYearToDate",
            "operatingCashFlow": next(iter(numbers)),
            "filingUrl": filing["sourceUrl"],
        }
        for (start, finish), numbers in sorted(
            values.items(), key=lambda item: item[0][1]
        )
        if len(numbers) == 1
    ]


def _reported_segments(facts: list[dict], filing: dict, rows: list[dict]) -> list[dict]:
    """Reuse the filing-domain revenue rules with the report's comparable periods."""
    if not filing["form"].startswith(("10-K", "10-Q")):
        return []
    segments = []
    annual = filing["form"].startswith("10-K")
    axes = frozenset({"StatementBusinessSegmentsAxis", "ProductOrServiceAxis"})
    comparable_periods = {(row["periodStart"], row["periodEnd"]) for row in rows}
    for end in sorted({row["periodEnd"] for row in rows}):
        period_facts = [
            fact for fact in facts if (fact.get("period") or {}).get("endDate") == end
        ]
        if not annual:
            # Issuers can qualify segment facts with the generic operating-segments member.
            period_facts = [
                {
                    **fact,
                    "dimensions": [
                        dimension
                        for dimension in (fact.get("dimensions") or [])
                        if not (
                            dimension.get("kind") == "explicit"
                            and (dimension.get("dimension") or "").endswith(
                                "}ConsolidationItemsAxis"
                            )
                            and (dimension.get("member") or "").endswith(
                                "}OperatingSegmentsMember"
                            )
                        )
                    ],
                }
                for fact in period_facts
            ]
        for segment in _segment_revenue(
            period_facts,
            {"reportDate": end, "accessionNo": filing["accession"]},
            filing["cik"],
            annual=annual,
            axes=axes,
        ):
            if (segment["periodStart"], segment["periodEnd"]) not in comparable_periods:
                continue
            segments.append(
                {
                    "periodStart": segment["periodStart"],
                    "periodEnd": segment["periodEnd"],
                    "segment": segment["label"],
                    "axis": segment["axis"],
                    "revenue": segment["value"],
                    "unit": segment["unit"],
                    "filingUrl": filing["sourceUrl"],
                }
            )
    return sorted(segments, key=lambda row: (row["axis"], row["segment"], row["periodEnd"]))[:40]


def _visible_blocks(source: str) -> list[str]:
    try:
        document = html.fromstring(
            source.encode(), parser=html.HTMLParser(encoding="utf-8")
        )
    except (ValueError, etree.LxmlError):
        return []
    for node in document.xpath("//script|//style|//*[name()='ix:header' or @hidden]"):
        if node.getparent() is None:
            continue
        node.drop_tree()
    for node in document.xpath("//*[contains(@style, 'display')]"):
        if node.getparent() is not None and re.search(
            r"(?:^|;)\s*display\s*:\s*none\b", node.get("style", ""), re.IGNORECASE
        ):
            node.drop_tree()
    blocks = []
    for node in document.xpath("//p|//div|//li|//h1|//h2|//h3|//h4|//h5|//h6|//tr"):
        if node.tag == "tr":
            cells = [
                " ".join(cell.text_content().split())
                for cell in node.xpath("./td|./th")
            ]
            line = " | ".join(cell for cell in cells if cell)
        elif node.xpath(
            "ancestor::table|./descendant::*[self::p or self::div or self::li or self::table]"
        ):
            continue
        else:
            line = " ".join(node.text_content().split())
        if line:
            blocks.append(line)
    return blocks


def _excerpts(source: str, filing: dict) -> list[dict]:
    blocks = _visible_blocks(source)
    if filing["form"].startswith("8-K"):
        # Current reports are organized by event Item (e.g. 5.02), irrespective of topic keywords.
        excerpts = []
        for index, line in enumerate(blocks):
            header = ITEM_HEADER_RE.match(line)
            if not header or not re.fullmatch(r"\d\.\d{2}", header["code"]):
                continue
            passage = [line]
            for following in blocks[index + 1:index + 6]:
                if ITEM_HEADER_RE.match(following) or following.casefold().strip(". ") in {"signature", "signatures"}:
                    break
                passage.append(following)
            excerpts.append({"topic": "currentReportItem", "itemCode": header["code"],
                             "text": "\n".join(passage)[:660], "sourceUrl": filing["sourceUrl"]})
        if excerpts:
            return excerpts[:12]
    management_code = "2" if filing["form"].startswith("10-Q") else "7"
    management = None
    topics: dict[str, list[tuple[int, int]]] = {
        key: [] for key in ("business", *_TOPICS, "riskFactors")
    }
    item = ""
    item_codes = []
    for index, line in enumerate(blocks):
        if (header := ITEM_HEADER_RE.match(line)) and len(line) < 200:
            item = header["code"].upper()
            if item == management_code and "discussion" in line.casefold():
                management = index
        item_codes.append(item)
        if index < 1 or re.search(
            r"forward.looking statements|you should carefully read|should be read in conjunction",
            line,
            re.IGNORECASE,
        ):
            continue
        if filing["form"].startswith("10-K") and item == "1" and len(line) >= 120:
            topics["business"].append((3 if len(line) >= 180 else 2, index))
        for topic, pattern in _TOPICS.items():
            if topic == "managementDiscussion" and (
                item != management_code or management is None or index <= management
            ):
                continue
            if not re.search(pattern, line, re.IGNORECASE):
                continue
            score = (3 if len(line) >= 140 else 0) + (
                2 if item == management_code else 0
            )
            if re.search(r"\$|\d+\s?%|20\d{2}", line):
                score += 2
            if topic == "materialDevelopments":
                if re.search(
                    r"material adverse|is defined as|long-term|may be affected",
                    line,
                    re.IGNORECASE,
                ):
                    score -= 2
                if re.search(
                    r"(?:data incident|cybersecurity incident|fire|export controls?)",
                    line,
                    re.IGNORECASE,
                ):
                    score += 3
            if topic == "operatingCashFlow" and re.search(
                r"from (?:operating|finance) leases", line, re.IGNORECASE
            ):
                continue
            topics[topic].append((score, index))
        if item == "1A" and len(line) >= 130:
            topics["riskFactors"].append((3, index))
    excerpts = []
    used = set()
    for topic, candidates in topics.items():
        for _, index in sorted(candidates, key=lambda match: (-match[0], match[1]))[
            : 6 if topic == "materialDevelopments" else 3
        ]:
            if index in used:
                continue
            following = (
                blocks[index + 1 : index + 5] if len(blocks[index]) < 180 else []
            )
            if following:
                next_item = next((i for i, line in enumerate(following) if ITEM_HEADER_RE.match(line)), len(following))
                following = following[:next_item]
            excerpt = "\n".join([blocks[index], *following])[:660].strip()
            if len(excerpt) < 120:
                continue
            used.add(index)
            excerpts.append(
                {"topic": topic, "text": excerpt, "sourceUrl": filing["sourceUrl"],
                 **({"itemCode": item_codes[index]} if item_codes[index] else {})}
            )
    return excerpts


def _analyze(source: str, filing: dict) -> dict:
    facts = _facts(source)
    fiscal_year, focus = _fiscal_focus(facts, filing["reportDate"])
    filing = {**filing, "fiscalYear": fiscal_year, "fiscalQuarter": focus}
    rows = _metric_rows(facts, filing)
    return {
        "filing": filing,
        "rows": rows,
        "unit": "USD" if rows else None,
        "excerpts": _excerpts(source, filing),
        "operatingCashFlow": _operating_cash_flow(facts, filing),
        "segmentRevenue": _reported_segments(facts, filing, rows),
    }


async def read_filing_evidence(
    ticker: str,
    form: str = "10-Q",
    report_date: str = "",
    year: int | None = None,
    quarter: int | None = None,
) -> dict[str, Any]:
    """Match an original form by exact SEC report date or issuer fiscal year/quarter."""
    ticker, form = ticker.strip().upper().replace(".", "-"), form.strip().upper()
    base: dict[str, Any] = {
        "ticker": ticker,
        "source": "SEC EDGAR",
        "rows": [],
        "excerpts": [],
    }
    if not re.fullmatch(r"[A-Z][A-Z0-9-]{0,9}", ticker) or form not in _FORMS:
        return {
            **base,
            "status": "unavailable",
            "reason": "invalid_request",
            "message": "유효한 SEC 티커와 공시 양식을 입력해 주세요.",
        }
    try:
        if report_date:
            report_date = date.fromisoformat(report_date).isoformat()
        if year is not None and not 1900 <= year <= 2100:
            raise ValueError
        if quarter is not None and not (
            1 <= quarter <= 4 and year and form.startswith("10-Q")
        ):
            raise ValueError
        if year is not None and form.startswith("8-K"):
            raise ValueError
    except ValueError:
        return {
            **base,
            "status": "unavailable",
            "reason": "invalid_request",
            "message": "보고 기간 종료일 또는 보고서의 회계연도·분기를 확인해 주세요.",
        }

    client = FilingSourceClient(SecClient().base_url)
    candidates = {}
    stored_checked = False
    try:
        async with asyncio.timeout(8):
            candidates = {
                row["accession"]: row
                for row in await _stored_filings(
                    client, ticker, form, report_date, year
                )
            }
            stored_checked = True
    except (SecReadError, TimeoutError):
        pass
    public_checked = False
    if os.getenv("SEC_USER_AGENT", "").strip() and (not report_date or not candidates):
        try:
            public = await asyncio.to_thread(
                _public_filings, ticker, form, report_date, year
            )
            candidates.update({row["accession"]: row for row in public})
            public_checked = True
        except ResearchCanvasDataError:
            pass

    metadata = None
    for filing in sorted(
        candidates.values(),
        key=lambda row: (row["filingDate"] if form.startswith("8-K") else row["reportDate"],
                         row["filingDate"], row["accession"]),
        reverse=True,
    ):
        try:
            source, stored_document = await _document(client, filing)
        except ResearchCanvasDataError:
            if report_date or year is None:
                metadata = filing
                break
            continue
        evidence = await asyncio.to_thread(_analyze, source, filing)
        filing = evidence["filing"]
        if (year is not None and filing["fiscalYear"] != year) or (
            quarter is not None and filing["fiscalQuarter"] != f"Q{quarter}"
        ):
            continue
        limitations = []
        if not report_date and not public_checked:
            limitations.append(
                "저장된 SEC 제출 이력에서 확인한 결과이며 공개 SEC 제출 목록을 별도로 확인하지 않았습니다."
            )
        if not evidence["excerpts"]:
            limitations.append(
                "원문에서 인용할 수 있는 관련 발췌를 확인하지 못했습니다."
            )
        if not evidence["rows"]:
            limitations.append(
                "이 원문에서 단위와 기간이 확인된 비교 재무 수치를 찾지 못했습니다."
            )
        return {
            **base,
            **evidence,
            "status": "ready"
            if evidence["excerpts"] or evidence["rows"]
            else "partial",
            "sourceUrl": filing["sourceUrl"],
            "storedDocument": stored_document,
            "asOf": filing["reportDate"],
            "limitations": limitations,
        }
    if metadata:
        return {
            **base,
            "status": "partial",
            "filing": metadata,
            "asOf": metadata["reportDate"],
            "sourceUrl": metadata["sourceUrl"],
            "message": "공시 메타데이터를 확인했지만 해당 원문을 읽을 수 없습니다.",
        }
    return {
        **base,
        "status": "unavailable",
        "reason": "filing_not_found" if stored_checked or public_checked else "source_unavailable",
        "message": "지정한 양식과 보고 기간에 일치하는 SEC 원문을 확인하지 못했습니다.",
    }
