"""Read-only Research Canvas sources and normalized dated evidence."""

from __future__ import annotations

import asyncio
import csv
import hashlib
import io
import json
import math
import os
import re
import time
from datetime import date, timedelta
from itertools import pairwise
from threading import Lock

import httpx

from domains.sec_ixbrl.extractor import extract
from domains.tenk.sec_client import SecClient, SecReadError


class ResearchCanvasDataError(Exception):
    def __init__(self, message: str, status: int = 503):
        super().__init__(message)
        self.status = status


class SecLocalDataMissing(ResearchCanvasDataError):
    """The local SEC service returned no usable data for the issuer."""


SEC_FILE = "https://www.sec.gov/files/company_tickers.json"
FRED_HOST = "https://fred.stlouisfed.org"
FRED_MONTHLY_PRICE_INDEXES = {
    "CPIAUCSL": ("US headline CPI", "Index 1982–1984 = 100"),
    "CPILFESL": ("US core CPI excluding food and energy", "Index 1982–1984 = 100"),
    "PCEPI": ("US headline PCE price index", "Index 2017 = 100"),
    "PCEPILFE": ("US core PCE price index excluding food and energy", "Index 2017 = 100"),
    "PPIFIS": ("US final-demand PPI", "Index November 2009 = 100"),
    "CUSR0000SAC": ("US CPI commodities", "Index 1982–1984 = 100"),
    "CUSR0000SAS": ("US CPI services", "Index 1982–1984 = 100"),
    "CUSR0000SAH1": ("US CPI shelter", "Index 1982–1984 = 100"),
    "CPIUFDSL": ("US CPI food", "Index 1982–1984 = 100"),
    "CPITRNSL": ("US CPI transportation", "Index 1982–1984 = 100"),
    "DDURRG3M086SBEA": ("US PCE durable goods price index", "Index 2017 = 100"),
    "DNDGRG3M086SBEA": ("US PCE nondurable goods price index", "Index 2017 = 100"),
    "DSERRG3M086SBEA": ("US PCE services price index", "Index 2017 = 100"),
}
FRED_CATALOG = {
    "WALCL": "US Federal Reserve total assets; weekly Wednesday; USD millions",
    "WDTGAL": "US Treasury General Account at the Fed; weekly Wednesday; USD millions",
    "RRPONTSYD": "US overnight reverse repo operations; daily; USD billions",
    "SOFR": "US secured overnight financing rate; daily; percent",
    "IORB": "US interest on reserve balances; daily; percent",
    "NFCI": "Chicago Fed US financial conditions index; weekly; index",
    "DFEDTARL": "Federal funds target range lower limit; daily; percent",
    "DFEDTARU": "Federal funds target range upper limit; daily; percent",
    "DFF": "Effective federal funds rate; daily; percent",
    "FEDFUNDS": "US effective federal funds rate; monthly; percent",
    "DGS10": "US ten-year Treasury yield; daily; percent",
    "UNRATE": "US unemployment rate; monthly; percent",
    "DCOILWTICO": "WTI Cushing spot price; daily; USD per barrel",
    "CES0500000003": "US average hourly earnings, all employees, total private; monthly; USD per hour; seasonally adjusted",
    **{
        code: f"{label}; monthly; index; seasonally adjusted"
        for code, (label, _) in FRED_MONTHLY_PRICE_INDEXES.items()
    },
    "STLPPM": (
        "St. Louis Fed Price Pressures Measure, probability PCE inflation exceeds "
        "2.5% over the next 12 months; monthly; probability (0–1); not seasonally adjusted"
    ),
    "PPCDFSA066MSFRBPHI": (
        "Philadelphia Fed manufacturing survey current prices paid; monthly; "
        "zero-centered diffusion index (percent reporting increases minus decreases); seasonally adjusted"
    ),
    "PRCDFSA066MSFRBPHI": (
        "Philadelphia Fed manufacturing survey current prices received; monthly; "
        "zero-centered diffusion index (percent reporting increases minus decreases); seasonally adjusted"
    ),
    "STICKCPIM159SFRBATL": (
        "Atlanta Fed sticky-price CPI inflation; monthly; percent change from year ago; seasonally adjusted"
    ),
    "PCETRIM12M159SFRBDAL": (
        "Dallas Fed trimmed mean PCE inflation; monthly; percent change from year ago; seasonally adjusted"
    ),
    "GDP": "US nominal GDP; quarterly; USD billions",
    "GDPC1": "US real GDP; quarterly; chained 2017 USD billions",
    "BOGZ1LM883164105Q": "US all domestic sectors corporate equities market value (Fed Z.1, nonfinancial + financial); quarterly, end of period; USD millions; not seasonally adjusted",
    "BOGZ1LM883164115Q": "US all domestic sectors public corporate equities market value (Fed Z.1); quarterly, end of period; USD millions; not seasonally adjusted",
    "NCBEILQ027S": "US nonfinancial corporate business corporate equities market value (Fed Z.1); quarterly, end of period; USD millions; not seasonally adjusted",
    "FBCELLQ027S": "US domestic financial sectors corporate equities market value (Fed Z.1); quarterly, end of period; USD millions; not seasonally adjusted",
    "DDDM01USA156NWDB": "World Bank US stock market capitalization to GDP; annual; percent; not seasonally adjusted",
    "ECBASSETSW": "Eurosystem total assets; weekly; EUR millions",
    "JPNASSETS": "Bank of Japan total assets; monthly, end of period; JPY hundreds of millions",
    "M2SL": "US M2 money supply; monthly; USD billions",
    "PSAVERT": "US personal saving rate; monthly; percent",
    "PMSAVE": "US personal saving; monthly; USD billions",
    "W006RC1Q027SBEA": "US federal government current tax receipts; quarterly; USD billions",
    "IMPGS": "US imports of goods and services; quarterly; USD billions",
    "GPDI": "US gross private domestic investment; quarterly; USD billions",
    "GCE": "US government consumption expenditures and gross investment; quarterly; USD billions",
    "EXPGS": "US exports of goods and services; quarterly; USD billions",
    "NETEXP": "US net exports of goods and services; quarterly; USD billions",
    "BUSLOANS": "US commercial and industrial loans, all commercial banks; monthly; USD billions",
    "TOTRESNS": "US reserves of depository institutions, total; monthly; USD billions",
    "BAMLH0A0HYM2": "ICE BofA US High Yield Index Option-Adjusted Spread; daily; percent",
}
FRED_UNITS = {
    "WALCL": "Millions of USD",
    "WDTGAL": "Millions of USD",
    "RRPONTSYD": "Billions of USD",
    "ECBASSETSW": "Millions of EUR",
    "JPNASSETS": "Hundreds of millions of JPY",
    "M2SL": "Billions of USD",
    "PSAVERT": "Percent",
    "PMSAVE": "Billions of Dollars",
    "W006RC1Q027SBEA": "Billions of Dollars",
    "IMPGS": "Billions of Dollars",
    "GPDI": "Billions of Dollars",
    "GCE": "Billions of Dollars",
    "EXPGS": "Billions of Dollars",
    "NETEXP": "Billions of Dollars",
    "BUSLOANS": "Billions of U.S. Dollars",
    "TOTRESNS": "Billions of Dollars",
    "BAMLH0A0HYM2": "Percent",
    "NFCI": "Index",
    "SOFR": "Percent",
    "IORB": "Percent",
    "DFEDTARL": "Percent",
    "DFEDTARU": "Percent",
    "DFF": "Percent",
    "FEDFUNDS": "Percent",
    "DGS10": "Percent",
    "UNRATE": "Percent",
    "DCOILWTICO": "USD per barrel",
    "CES0500000003": "USD per hour",
    **{code: unit for code, (_, unit) in FRED_MONTHLY_PRICE_INDEXES.items()},
    "STLPPM": "Probability (0–1)",
    "PPCDFSA066MSFRBPHI": "Diffusion index",
    "PRCDFSA066MSFRBPHI": "Diffusion index",
    "STICKCPIM159SFRBATL": "Percent change from year ago",
    "PCETRIM12M159SFRBDAL": "Percent change from year ago",
    "GDP": "Billions of Dollars",
    "GDPC1": "Billions of Chained 2017 Dollars",
    "BOGZ1LM883164105Q": "Millions of U.S. Dollars",
    "BOGZ1LM883164115Q": "Millions of U.S. Dollars",
    "NCBEILQ027S": "Millions of U.S. Dollars",
    "FBCELLQ027S": "Millions of U.S. Dollars",
    "DDDM01USA156NWDB": "Percent",
}
SEC_METRICS = {
    "revenue": (
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "Revenues",
        "SalesRevenueNet",
    ),
    "operatingIncome": ("OperatingIncomeLoss",),
    "netIncome": ("NetIncomeLoss", "ProfitLoss"),
    "dilutedEps": ("EarningsPerShareDiluted",),
}
USD = {
    "revenue": "USD",
    "operatingIncome": "USD",
    "netIncome": "USD",
    "dilutedEps": "USD/shares",
}
KOREAN_DISCLOSURES = {"005930.KS": "00126380", "005935.KS": "00126380"}
DART_ANNUAL_REPORT = "11011"
DART_INTERIM_REPORTS = (("11014", "-09-30"), ("11012", "-06-30"), ("11013", "-03-31"))
DART_ACCOUNTS = {
    "revenue": {"ifrs-full_Revenue", "ifrs_Revenue"},
    "operatingIncome": {
        "dart_OperatingIncomeLoss",
        "ifrs-full_ProfitLossFromOperatingActivities",
    },
}


def read_source(
    url: str, *, params=None, sec=False, max_bytes: int = 24 * 1024 * 1024
) -> str:
    headers = {}
    if sec:
        user_agent = os.getenv("SEC_USER_AGENT", "").strip()
        if not user_agent:
            raise ResearchCanvasDataError(
                "SEC 조회에는 서버의 SEC_USER_AGENT 설정이 필요합니다."
            )
        headers["User-Agent"] = user_agent
    try:
        with httpx.stream(
            "GET", url, params=params, headers=headers, timeout=12
        ) as response:
            if response.status_code == 404:
                raise ResearchCanvasDataError("데이터를 찾을 수 없습니다.", 404)
            response.raise_for_status()
            data = bytearray()
            for chunk in response.iter_bytes():
                if len(data) + len(chunk) > max_bytes:
                    raise ResearchCanvasDataError(
                        "조회 결과가 크기 제한을 초과했습니다."
                    )
                data.extend(chunk)
        return data.decode("utf-8")
    except httpx.TimeoutException as error:
        raise ResearchCanvasDataError("데이터 제공처의 응답 시간이 초과되었습니다.", 504) from error
    except httpx.HTTPStatusError as error:
        status = error.response.status_code
        raise ResearchCanvasDataError(f"데이터 제공처가 HTTP {status}을 반환했습니다.", 502) from error
    except (httpx.HTTPError, UnicodeDecodeError) as error:
        raise ResearchCanvasDataError(
            "데이터 제공처에 연결할 수 없거나 응답을 읽을 수 없습니다."
        ) from error


_ORIGINAL_READ_SOURCE = read_source
_fred_obs_lock = Lock()
_fred_obs_cache: dict[tuple[str, date, date], tuple[float, list[dict]]] = {}
_FRED_OBS_TTL_SECONDS = 900
_FRED_OBS_MAX_ENTRIES = 256


def read_sec_json(url: str) -> dict:
    try:
        result = json.loads(read_source(url, sec=True))
        if isinstance(result, dict):
            return result
    except json.JSONDecodeError:
        pass
    raise ResearchCanvasDataError("SEC 조회 응답 형식이 올바르지 않습니다.")


_symbol_lock = Lock()
_symbol_cache: tuple[float, list[dict]] = (0, [])


def sec_symbols() -> list[dict]:
    global _symbol_cache
    with _symbol_lock:
        expires, symbols = _symbol_cache
        if time.monotonic() < expires:
            return symbols
        rows = read_sec_json(SEC_FILE).values()
        symbols = [
            {
                "ticker": row["ticker"],
                "name": row["title"],
                "cik": f"{row['cik_str']:010d}",
            }
            for row in rows
            if isinstance(row, dict)
            and isinstance(row.get("ticker"), str)
            and isinstance(row.get("title"), str)
            and isinstance(row.get("cik_str"), int)
            and 0 < row["cik_str"] < 10**10
        ]
        if not symbols:
            raise ResearchCanvasDataError("SEC 종목 목록이 비어 있습니다.")
        _symbol_cache = (time.monotonic() + 3600, symbols)
        return symbols


def _public_symbols(query: str) -> dict:
    term = query.strip().casefold()
    if not term:
        return {"symbols": []}
    matches = [
        (
            0
            if symbol["ticker"].casefold() == term
            else 1
            if symbol["ticker"].casefold().startswith(term)
            else 2,
            symbol,
        )
        for symbol in sec_symbols()
        if term in symbol["ticker"].casefold() or term in symbol["name"].casefold()
    ]
    matches.sort(key=lambda match: (match[0], match[1]["ticker"]))
    return {
        "symbols": [
            {key: symbol[key] for key in ("ticker", "name")}
            for _, symbol in matches[:12]
        ]
    }


async def search_symbols(query: str) -> dict:
    try:
        result = await SecClient().companies(query)
        matches = [
            {"ticker": row["ticker"], "name": row["name"]}
            for row in result["items"]
            if row.get("ticker") and row.get("name")
        ]
        if matches:
            return {"symbols": matches}
        if not os.getenv("SEC_USER_AGENT", "").strip():
            return {"symbols": []}
    except SecReadError:
        pass
    return await asyncio.to_thread(_public_symbols, query)


def _filing_url(cik: str, accession: str | None) -> str | None:
    if not isinstance(accession, str) or not re.fullmatch(
        r"\d{10}-\d{2}-\d{6}", accession
    ):
        return None
    return f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession.replace('-', '')}/{accession}-index.htm"


async def read_sec(ticker: str, *, overview: bool = False) -> dict:
    if not overview:
        return await _read_us_sec(ticker)
    ticker = ticker.upper()
    currency = "KRW" if ticker.endswith((".KS", ".KQ")) else "USD"
    source = "Open DART" if currency == "KRW" else "SEC EDGAR"
    try:
        if currency == "KRW":
            return await _read_dart_overview(ticker)
        payload = await _read_us_sec(ticker)
        latest = _latest_sec_results(payload["rows"], payload["annualFinancials"])
        return {
            **payload,
            "currency": currency,
            "latestResults": latest,
            **(
                {"asOf": latest[0]["periodEnd"], "sourceUrl": latest[0]["filingUrl"]}
                if latest
                else {}
            ),
            "segmentTimeline": _segment_timeline(payload["annualSegments"]),
        }
    except ResearchCanvasDataError as error:
        return {
            "ticker": ticker,
            "source": source,
            "currency": currency,
            "rows": [],
            "annualFinancials": [],
            "annualSegments": [],
            "quarterlySegments": [],
            "latestResults": [],
            "segmentTimeline": {"names": [], "rows": []},
            "status": "unavailable",
            "message": str(error),
        }


async def _read_us_sec(ticker: str) -> dict:
    ticker = ticker.upper().replace(".", "-")
    try:
        local = await _local_sec(ticker, SecClient())
    except SecReadError:
        local_missing = False
        if not os.getenv("SEC_USER_AGENT", "").strip():
            raise ResearchCanvasDataError("저장된 SEC 공시에 연결할 수 없습니다.") from None
    else:
        if local:
            return local
        local_missing = True

    if not os.getenv("SEC_USER_AGENT", "").strip():
        raise SecLocalDataMissing(
            "저장된 SEC 실적 데이터가 없으며 공개 SEC 조회 설정을 확인해야 합니다.", 404
        )
    try:
        public = await asyncio.to_thread(_public_sec, ticker)
    except ResearchCanvasDataError as error:
        if local_missing:
            raise SecLocalDataMissing(str(error), error.status) from error
        raise
    return {**public, "localMissing": local_missing}


def _segment_timeline(segments: list[dict]) -> dict:
    """Keep only report periods with the same unambiguous business segments."""
    periods: dict[str, dict] = {}
    seen = set()
    ambiguous = set()
    for segment in segments:
        period, name = segment["periodEnd"], segment["segment"]
        if not name or name in {"period", "__proto__", "constructor", "prototype"}:
            continue
        identity = (period, name)
        if identity in seen:
            ambiguous.add(period)
        seen.add(identity)
        periods.setdefault(period, {})[name] = segment["value"] / 10**9
    valid = {period: row for period, row in periods.items() if period not in ambiguous}
    names = sorted(valid[max(valid)]) if valid else []
    return {
        "names": names,
        "rows": [
            {"period": period, **row}
            for period, row in sorted(valid.items())
            if set(row) == set(names)
        ],
    }


def _latest_sec_results(rows: list[dict], annual: list[dict]) -> list[dict]:
    revenue = next(
        (row for row in rows if row["metric"] == "revenue" and row["filingUrl"]), None
    )
    last_year = next((row for row in reversed(annual) if row["filingUrl"]), None)
    if last_year and (
        revenue is None or last_year["periodEnd"] >= revenue["periodEnd"]
    ):
        return [
            {
                "metric": metric,
                "value": last_year[metric],
                "unit": "USD",
                "periodEnd": last_year["periodEnd"],
                "form": "연간 실적",
                "filingUrl": last_year["filingUrl"],
            }
            for metric in ("revenue", "operatingIncome")
            if last_year[metric] is not None
        ]
    if revenue is None:
        return []
    return [
        row
        for row in rows
        if row["metric"] in {"revenue", "operatingIncome"}
        and row["periodStart"] == revenue["periodStart"]
        and row["periodEnd"] == revenue["periodEnd"]
        and row["filingUrl"] == revenue["filingUrl"]
    ]


async def _dart_statement(
    client: httpx.AsyncClient, corp_code: str, year: int, report: str, period_end: str
) -> dict | None:
    response = await client.get(
        "/api/dart/fnlttSinglAcntAll.json",
        params={
            "corp_code": corp_code,
            "bsns_year": year,
            "reprt_code": report,
            "fs_div": "CFS",
        },
    )
    response.raise_for_status()
    report_data = response.json()
    if isinstance(report_data, dict) and report_data.get("status") == "013":
        return None
    if (
        not isinstance(report_data, dict)
        or report_data.get("status") != "000"
        or not isinstance(report_data.get("list"), list)
    ):
        raise ResearchCanvasDataError("Open DART 연결 재무제표를 조회할 수 없습니다.")
    accounts = report_data["list"]
    picked = {}
    # Income statements and comprehensive income statements may repeat the same account.
    for statement in ("IS", "CIS"):
        for metric, names in DART_ACCOUNTS.items():
            if metric in picked:
                continue
            matches = {
                (item.get("thstrm_amount"), item.get("rcept_no"))
                for item in accounts
                if isinstance(item, dict)
                and isinstance(item.get("thstrm_amount"), str)
                and isinstance(item.get("rcept_no"), str)
                and item.get("account_id") in names
                and item.get("sj_div") == statement
                and item.get("currency") == "KRW"
            }
            if len(matches) != 1:
                continue
            amount, receipt = next(iter(matches))
            if re.fullmatch(r"-?[0-9,]+", amount or "") and re.fullmatch(
                r"\d{14}", receipt or ""
            ):
                picked[metric] = (int(amount.replace(",", "")), receipt)
    if "revenue" not in picked:
        return None
    revenue, receipt = picked["revenue"]
    operating_income, income_receipt = picked.get("operatingIncome", (None, None))
    if receipt != income_receipt:
        operating_income = None
    return {
        "periodEnd": f"{year}{period_end}",
        "revenue": revenue,
        "operatingIncome": operating_income,
        "operatingMarginPct": 100 * operating_income / revenue
        if operating_income is not None and revenue
        else None,
        "filingUrl": f"https://dart.fss.or.kr/dsaf001/main.do?rcpNo={receipt}",
    }


async def _read_dart_overview(ticker: str) -> dict:
    corp_code = KOREAN_DISCLOSURES.get(ticker)
    if not corp_code:
        raise ResearchCanvasDataError(
            "이 종목의 Open DART 고유번호가 연결되어 있지 않습니다.", 404
        )
    today = date.today()
    async with httpx.AsyncClient(base_url=SecClient().base_url, timeout=15) as client:
        try:
            annual_responses = await asyncio.gather(
                *(
                    _dart_statement(
                        client, corp_code, year, DART_ANNUAL_REPORT, "-12-31"
                    )
                    for year in range(today.year - 1, today.year - 5, -1)
                )
            )
            annual = [statement for statement in annual_responses if statement][:3]
            latest_annual_year = int(annual[0]["periodEnd"][:4]) if annual else today.year - 5
            latest = None
            for year in range(today.year, latest_annual_year, -1):
                for report, period_end in DART_INTERIM_REPORTS:
                    if date.fromisoformat(f"{year}{period_end}") > today:
                        continue
                    latest = await _dart_statement(client, corp_code, year, report, period_end)
                    if latest:
                        break
                if latest:
                    break
        except (httpx.HTTPError, ValueError) as error:
            raise ResearchCanvasDataError(
                "Open DART 연결 재무제표를 읽을 수 없습니다."
            ) from error
    if latest is None and not annual:
        raise ResearchCanvasDataError("확인된 Open DART 연결 실적이 없습니다.", 404)
    most_recent = latest or annual[0]
    rows = [
        {
            "metric": metric,
            "value": most_recent[metric],
            "unit": "KRW",
            "periodEnd": most_recent["periodEnd"],
            "form": "분기 실적" if latest else "연간 실적",
            "filingUrl": most_recent["filingUrl"],
        }
        for metric in DART_ACCOUNTS
        if most_recent[metric] is not None
    ]
    return {
        "ticker": ticker,
        "source": "Open DART · 연결 재무제표",
        "currency": "KRW",
        "sourceUrl": most_recent["filingUrl"],
        "asOf": most_recent["periodEnd"],
        "rows": rows,
        "annualFinancials": list(reversed(annual)),
        "annualSegments": [],
        "quarterlySegments": [],
        "latestResults": rows,
        "segmentTimeline": {"names": [], "rows": []},
        "status": "ready",
    }


async def _local_sec(ticker: str, client: SecClient) -> dict | None:
    result = await client.companies_by_ticker(ticker)
    company = next(
        (row for row in result["items"] if row.get("ticker") == ticker), None
    )
    if company is None or not re.fullmatch(r"\d{10}", company.get("cik") or ""):
        return None
    cik = company["cik"]
    filings = (await client.filings(cik, status="downloaded"))["items"]
    filings = sorted(
        (
            row
            for row in filings
            if row.get("formType") in {"10-K", "10-Q", "10-K/A", "10-Q/A"}
        ),
        key=lambda row: row.get("reportDate") or "",
        reverse=True,
    )
    facts_by_tag: dict = {}
    segments: list[dict] = []
    annual_segments: dict[tuple[str, str], dict] = {}
    quarterly_reports: dict[tuple[str, str], tuple[tuple[str, str, str], list[dict]]] = {}
    recent = filings[:5]
    annual_filing = next((f for f in filings if f["formType"].startswith("10-K")), None)
    if annual_filing is None:
        annual_filings = await client.filings(cik, status="downloaded", form="10-K")
        annual_filing = next(iter(annual_filings["items"]), None)
    if annual_filing and annual_filing not in recent:
        recent.append(annual_filing)
    for filing in recent:
        accession = filing.get("accessionNo")
        if not _filing_url(cik, accession):
            continue
        source = await client.content(cik, accession)
        try:
            snapshot = await asyncio.to_thread(
                extract, source, hashlib.sha256(source.encode()).hexdigest()
            )
        except (ValueError, TypeError):
            continue
        facts = snapshot["facts"]
        _collect_local_facts(facts_by_tag, facts, filing)
        segments.extend(_segment_revenue(facts, filing, cik))
        _keep_quarterly_segment_reports(quarterly_reports, facts, filing, cik)
        if filing["formType"].startswith("10-K"):
            for segment in _segment_revenue(
                facts, filing, cik, annual=True
            ):
                key = (segment["periodEnd"], segment["member"])
                if (
                    key not in annual_segments
                    or segment["filed"] > annual_segments[key]["filed"]
                ):
                    annual_segments[key] = {**segment, "segment": segment["label"]}
    rows = _period_facts(facts_by_tag)
    annual = _annual_financials(facts_by_tag, cik)
    if not rows and not annual:
        return None
    result = _sec_payload(ticker, cik, "SEC EDGAR · 저장된 iXBRL 공시", rows, annual)
    result["companyName"] = company.get("name")
    periods = sorted({end for end, _ in annual_segments})[-3:]
    result["annualSegments"] = [
        s for (end, _), s in sorted(annual_segments.items()) if end in periods
    ]
    latest_segments = [
        item
        for item in segments
        if item["periodEnd"] == result["asOf"]
        and item["filingUrl"] == result["sourceUrl"]
    ]
    result["segments"] = latest_segments[:40]
    result["quarterlySegments"] = [
        row for period in sorted(quarterly_reports) for row in quarterly_reports[period][1]
    ]
    return result


_SEGMENT_AXES = {
    "StatementBusinessSegmentsAxis",
    "ProductOrServiceAxis",
    "GeographicalAxis",
}


def _qname_local(value: str | None) -> str:
    return (value or "").rsplit("}", 1)[-1]


_BUSINESS_SEGMENT_AXIS = "StatementBusinessSegmentsAxis"
_US_GAAP = "{http://fasb.org/us-gaap/"
_CONSOLIDATION_ITEMS_AXIS = re.compile(r"\{http://fasb\.org/(?:us-gaap|srt)/\d{4}\}ConsolidationItemsAxis")
_OPERATING_SEGMENTS_MEMBER = re.compile(r"\{http://fasb\.org/us-gaap/\d{4}\}OperatingSegmentsMember")


def _operating_segments_qualifier(dimension: dict) -> bool:
    axis, member = dimension.get("dimension") or "", dimension.get("member") or ""
    return (
        dimension.get("kind") == "explicit"
        and _CONSOLIDATION_ITEMS_AXIS.fullmatch(axis) is not None
        and _OPERATING_SEGMENTS_MEMBER.fullmatch(member) is not None
    )


def _keep_quarterly_segment_reports(
    reports: dict[tuple[str, str], tuple[tuple[str, str, str], list[dict]]],
    facts: list[dict], filing: dict, cik: str,
) -> None:
    form = filing.get("formType")
    filed, report_date, accession = (filing.get(key) for key in ("filingDate", "reportDate", "accessionNo"))
    if form not in {"10-Q", "10-Q/A"} or not _filing_url(cik, accession):
        return
    try:
        date.fromisoformat(filed)
    except (TypeError, ValueError):
        return

    by_period: dict[tuple[str, str], list[dict]] = {}
    for row in _segment_revenue(facts, filing, cik, comparative_quarters=True):
        by_period.setdefault((row["periodStart"], row["periodEnd"]), []).append({
            **row, "reportDate": report_date, "form": form,
            "periodRole": "reported" if row["periodEnd"] == report_date else "comparative",
        })

    # Choose one source for an entire period to avoid combining incompatible segment disclosures.
    source = (filed, report_date, accession)
    for period, rows in by_period.items():
        if period not in reports or source > reports[period][0]:
            reports[period] = (source, sorted(rows, key=lambda row: row["member"]))


def _segment_revenue(
    facts: list[dict], filing: dict, cik: str, *, annual: bool = False,
    axes: frozenset[str] | None = None, comparative_quarters: bool = False,
) -> list[dict]:
    """Preserve explicit reporting axes; never treat different axes as additive."""
    if axes is None:
        axes = frozenset({_BUSINESS_SEGMENT_AXIS} if annual or comparative_quarters else _SEGMENT_AXES)
    try:
        comparison_end = date.fromisoformat(filing["reportDate"]) if comparative_quarters else None
    except (KeyError, TypeError, ValueError):
        return []
    groups: dict[tuple, dict] = {}
    conflicts = set()
    for item in facts:
        tag = item.get("localName")
        dimensions = item.get("dimensions") or []
        if annual:
            # Some annual reports qualify every operating segment with this same consolidation member.
            dimensions = [
                d
                for d in dimensions
                if not (
                    d.get("kind") == "explicit"
                    and _qname_local(d.get("dimension")) == "ConsolidationItemsAxis"
                    and _qname_local(d.get("member")) == "OperatingSegmentsMember"
                )
            ]
        elif comparative_quarters:
            dimensions = [dimension for dimension in dimensions if not _operating_segments_qualifier(dimension)]
        period = item.get("period") or {}
        unit = item.get("unit") or {}
        if (
            tag not in SEC_METRICS["revenue"]
            or len(dimensions) != 1
            or item.get("normalizationStatus") != "ok"
            or not str(item.get("conceptQName", "")).startswith(
                "{http://fasb.org/us-gaap/"
            )
            or unit.get("numerator") != ["{http://www.xbrl.org/2003/iso4217}USD"]
            or unit.get("denominator") != []
            or (not (annual or comparative_quarters) and period.get("endDate") != filing.get("reportDate"))
        ):
            continue
        dimension = dimensions[0]
        axis = _qname_local(dimension.get("dimension"))
        member = _qname_local(dimension.get("member"))
        if (
            axis not in axes
            or (comparative_quarters and not (dimension.get("dimension") or "").startswith(_US_GAAP))
            or not member
            or dimension.get("kind") != "explicit"
        ):
            continue
        try:
            start, end = (
                date.fromisoformat(period[key]) for key in ("startDate", "endDate")
            )
            value = float(item["normalizedValue"])
        except (KeyError, ValueError, TypeError):
            continue
        if not _duration_matches(start, end, annual) or not math.isfinite(value):
            continue
        if comparison_end is not None and end != comparison_end and not _duration_matches(end, comparison_end, annual=True):
            continue
        key = (tag, axis, member, start, end)
        if key in groups and groups[key]["value"] != value:
            conflicts.add(key)
        groups[key] = {
            "tag": tag,
            "axis": axis,
            "member": member,
            "label": re.sub(
                r"(?<=[a-z0-9])(?=[A-Z])",
                " ",
                member.removesuffix("Member").removesuffix("Segment"),
            ),
            "value": value,
            "unit": "USD",
            "periodStart": start.isoformat(),
            "periodEnd": end.isoformat(),
            "filed": filing.get("filingDate"),
            "filingUrl": _filing_url(cik, filing.get("accessionNo")),
        }
    # One tag per axis prevents alternate tags for the same segment being added together.
    valid_rows = [row for key, row in groups.items() if key not in conflicts]
    selected_tags = {}
    for tag in SEC_METRICS["revenue"]:
        for row in valid_rows:
            if row["tag"] == tag:
                selected_tags.setdefault(row["axis"], tag)
    return [row for row in valid_rows if selected_tags[row["axis"]] == row["tag"]]


def _collect_local_facts(gathered: dict, facts: list[dict], filing: dict) -> None:
    tags = {tag: metric for metric, concepts in SEC_METRICS.items() for tag in concepts}
    document_period = filing.get("reportDate")
    fiscal_period = next(
        (
            item.get("normalizedValue")
            for item in facts
            if item.get("localName") == "DocumentFiscalPeriodFocus"
        ),
        None,
    )
    fiscal_year = next(
        (str(item.get("normalizedValue")).strip() for item in facts
         if item.get("localName") == "DocumentFiscalYearFocus"),
        "",
    )
    fiscal_year = int(fiscal_year) if re.fullmatch(r"[1-2][0-9]{3}", fiscal_year) else None
    if fiscal_period == "FY":
        fiscal_period = "Q4"
    for item in facts:
        tag = item.get("localName")
        if (
            tag not in tags
            or item.get("dimensions")
            or item.get("normalizationStatus") != "ok"
        ):
            continue
        if not str(item.get("conceptQName", "")).startswith(
            "{http://fasb.org/us-gaap/"
        ):
            continue
        unit = item.get("unit") or {}
        numerator = unit.get("numerator")
        denominator = unit.get("denominator")
        if numerator != ["{http://www.xbrl.org/2003/iso4217}USD"]:
            continue
        expected_denominator = (
            ["{http://www.xbrl.org/2003/instance}shares"]
            if tags[tag] == "dilutedEps"
            else []
        )
        if denominator != expected_denominator:
            continue
        period = item.get("period") or {}
        if period.get("endDate") != document_period:
            try:
                comparable_year = filing["formType"].startswith(
                    "10-K"
                ) and _duration_matches(
                    date.fromisoformat(period["startDate"]),
                    date.fromisoformat(period["endDate"]),
                    True,
                )
            except (KeyError, TypeError, ValueError):
                comparable_year = False
            if not comparable_year:
                continue
        try:
            normalized = float(item["normalizedValue"])
        except (KeyError, ValueError, TypeError):
            continue
        definition = gathered.setdefault(tag, {"units": {}})
        group = definition["units"].setdefault(USD[tags[tag]], [])
        group.append(
            {
                "start": period.get("startDate"),
                "end": period.get("endDate"),
                "filed": filing.get("filingDate"),
                "form": filing["formType"],
                "accn": filing["accessionNo"],
                "val": normalized,
                "fiscalQuarter": fiscal_period if period.get("endDate") == document_period else None,
                "fiscalYear": fiscal_year if period.get("endDate") == document_period else None,
            }
        )


def _sec_payload(
    ticker: str, cik: str, source: str, rows: list[dict], annual: list[dict]
) -> dict:
    rows = [{**row, "filingUrl": _filing_url(cik, row["accession"])} for row in rows]
    latest = max([*rows, *annual], key=lambda item: item["periodEnd"])
    return {
        "ticker": ticker,
        "source": source,
        "sourceUrl": latest["filingUrl"],
        "asOf": latest["periodEnd"],
        "annualFinancials": annual,
        "annualSegments": [],
        "quarterlySegments": [],
        "status": "ready",
        "rows": rows,
    }


def _public_sec(ticker: str) -> dict:
    company = next(
        (symbol for symbol in sec_symbols() if symbol["ticker"] == ticker), None
    )
    if company is None:
        raise ResearchCanvasDataError("SEC에 등록된 종목을 찾을 수 없습니다.", 404)
    cik = company["cik"]
    source_url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
    gaap = read_sec_json(source_url).get("facts", {}).get("us-gaap", {})
    rows = _period_facts(gaap)
    annual = _annual_financials(gaap, cik)
    if not rows and not annual:
        raise ResearchCanvasDataError("비교할 US GAAP 실적 데이터가 없습니다.", 404)
    return {
        **_sec_payload(ticker, cik, "SEC EDGAR Company Facts", rows, annual),
        "companyName": company["name"],
    }


def _duration_matches(start: date, end: date, annual: bool) -> bool:
    days = (end - start).days
    return 350 <= days <= 380 if annual else 70 <= days <= 110


def _annual_financials(gaap: dict, cik: str) -> list[dict]:
    periods: dict = {}
    for row in _period_facts(gaap, annual=True):
        periods.setdefault(row["periodEnd"], {})[row["metric"]] = row
    result = []
    for end, metrics in sorted(periods.items()):
        revenue = metrics.get("revenue")
        if not revenue:
            continue
        income = metrics.get("operatingIncome")
        income_value = (
            income["value"]
            if income
            and income["periodStart"] == revenue["periodStart"]
            and income["accession"] == revenue["accession"]
            else None
        )
        result.append(
            {
                "periodEnd": end,
                "revenue": revenue["value"],
                "operatingIncome": income_value,
                "operatingMarginPct": 100 * income_value / revenue["value"]
                if revenue["value"] and income_value is not None
                else None,
                "filingUrl": _filing_url(cik, revenue["accession"]),
                "filed": revenue["filed"],
            }
        )
    return result[-3:]


def _period_facts(
    gaap: dict, *, annual: bool = False, through: date | None = None, quarter_limit: int = 8
) -> list[dict]:
    rows = []
    forms = {"10-K", "10-K/A"} if annual else {"10-K", "10-K/A", "10-Q", "10-Q/A"}
    for metric, tags in SEC_METRICS.items():
        if annual and metric not in {"revenue", "operatingIncome"}:
            continue
        periods = {}
        for tag in tags:
            definition = gaap.get(tag, {})
            for fact in definition.get("units", {}).get(USD[metric], []):
                if fact.get("form") not in forms:
                    continue
                try:
                    start, end = (
                        date.fromisoformat(fact[key]) for key in ("start", "end")
                    )
                    filed = date.fromisoformat(fact["filed"])
                    value = fact["val"]
                    if (
                        not _duration_matches(start, end, annual)
                        or not math.isfinite(value)
                        or (through is not None and filed > through)
                    ):
                        continue
                except (KeyError, TypeError, ValueError):
                    continue
                prior = periods.get(end)
                if prior is not None and prior["filed"] >= filed.isoformat():
                    continue
                periods[end] = {
                    "metric": metric,
                    "label": definition.get("label") or tag,
                    "value": value,
                    "unit": USD[metric],
                    "form": fact["form"],
                    "periodStart": start.isoformat(),
                    "periodEnd": end.isoformat(),
                    "filed": filed.isoformat(),
                    "accession": fact.get("accn"),
                    "fiscalQuarter": fact.get("fiscalQuarter"),
                    "fiscalYear": fact.get("fiscalYear"),
                }
        rows.extend(periods[period] for period in sorted(periods, reverse=True)[:quarter_limit])
    return sorted(rows, key=lambda row: row["periodEnd"], reverse=True)


def read_fred(series: str) -> dict:
    series = series.upper()
    rows = read_fred_observations(series, date.today() - timedelta(days=365 * 5))
    catalog_entry = FRED_CATALOG.get(series)
    frequency = catalog_entry.split("; ")[1] if catalog_entry else None
    from .fred_series import resolve_series

    verified = resolve_series(series) if series not in FRED_CATALOG else {}
    return {
        "series": series,
        **verified,
        "unit": FRED_UNITS.get(series) or verified.get("unit"),
        "frequency": frequency or verified.get("frequency"),
        "source": "FRED",
        "sourceUrl": f"{FRED_HOST}/series/{series}",
        "asOf": rows[-1]["date"],
        "status": "ready",
        "rows": rows[-240:],
    }


_FRED_HTML_ROW = re.compile(
    r"<th[^>]*>\s*(\d{4}-\d{2}-\d{2})\s*</th>\s*<td[^>]*>\s*([-+]?\d+(?:\.\d+)?)\s*</td>"
)
_FRED_EXTRA_ROW = re.compile(r"#(\d{4}-\d{2}-\d{2})\|\s*([-+]?\d+(?:\.\d+)?)")
_FRED_API_OBSERVATIONS_URL = "https://api.stlouisfed.org/fred/series/observations"


def _parse_fred_csv(raw: str, series: str) -> list[dict]:
    records = csv.DictReader(io.StringIO(raw.lstrip("\ufeff")))
    date_key = next(
        (
            key
            for key in ("observation_date", "DATE")
            if key in (records.fieldnames or [])
        ),
        None,
    )
    if not date_key or series not in (records.fieldnames or []):
        raise ResearchCanvasDataError(
            "FRED 시계열을 찾을 수 없거나 응답 형식이 달라졌습니다.", 404
        )
    rows = []
    for record in records:
        try:
            observed = date.fromisoformat(record[date_key]).isoformat()
            value = float(record[series])
        except (TypeError, ValueError):
            continue
        if math.isfinite(value):
            rows.append({"date": observed, "value": value})
    return rows


def _parse_fred_data_html(raw: str, start: date) -> list[dict]:
    cutoff = start.isoformat()
    by_date: dict[str, float] = {}
    for pattern in (_FRED_HTML_ROW, _FRED_EXTRA_ROW):
        for match in pattern.finditer(raw):
            raw_date, raw_value = match.group(1), match.group(2)
            try:
                observed = date.fromisoformat(raw_date).isoformat()
                value = float(raw_value)
            except (TypeError, ValueError):
                continue
            if observed >= cutoff and math.isfinite(value):
                by_date[observed] = value
    return [{"date": observed, "value": value} for observed, value in by_date.items()]


def _parse_fred_api_json(raw: str, start: date) -> list[dict]:
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as error:
        raise ResearchCanvasDataError(
            "FRED API 응답 형식이 올바르지 않습니다."
        ) from error
    observations = payload.get("observations") if isinstance(payload, dict) else None
    if not isinstance(observations, list):
        raise ResearchCanvasDataError(
            "FRED 시계열을 찾을 수 없거나 응답 형식이 달라졌습니다.", 404
        )
    cutoff = start.isoformat()
    by_date: dict[str, float] = {}
    for item in observations:
        if not isinstance(item, dict):
            continue
        try:
            observed = date.fromisoformat(str(item.get("date"))).isoformat()
            value = float(str(item.get("value")))
        except (TypeError, ValueError):
            continue
        if observed >= cutoff and math.isfinite(value):
            by_date[observed] = value
    return [{"date": observed, "value": value} for observed, value in by_date.items()]


def read_fred_observations(series: str, start: date) -> list[dict]:
    series = series.upper()
    if not re.fullmatch(r"[A-Z0-9_-]{1,80}", series):
        raise ResearchCanvasDataError("유효하지 않은 FRED 시계열 ID입니다.", 400)
    api_key = os.getenv("FRED_API_KEY", "").strip()
    use_cache = read_source is _ORIGINAL_READ_SOURCE and not api_key
    cache_key = (series, start, date.today())
    if use_cache:
        with _fred_obs_lock:
            cached = _fred_obs_cache.get(cache_key)
            if cached and time.monotonic() < cached[0]:
                return [row.copy() for row in cached[1]]

    if api_key:
        raw = read_source(
            _FRED_API_OBSERVATIONS_URL,
            params={
                "series_id": series,
                "api_key": api_key,
                "file_type": "json",
                "observation_start": start.isoformat(),
            },
            max_bytes=8 * 1024 * 1024,
        )
        rows = _parse_fred_api_json(raw, start)
    else:
        raw = read_source(f"{FRED_HOST}/data/{series}", max_bytes=8 * 1024 * 1024)
        if raw.lstrip("\ufeff").startswith(("observation_date,", "DATE,")):
            rows = _parse_fred_csv(raw, series)
        else:
            rows = _parse_fred_data_html(raw, start)
    if not rows:
        raise ResearchCanvasDataError(
            "FRED 시계열을 찾을 수 없거나 유효한 관측값이 없습니다.", 404
        )
    sorted_rows = sorted(rows, key=lambda row: row["date"])
    if use_cache:
        with _fred_obs_lock:
            if len(_fred_obs_cache) >= _FRED_OBS_MAX_ENTRIES:
                oldest = next(iter(_fred_obs_cache))
                del _fred_obs_cache[oldest]
            _fred_obs_cache[cache_key] = (
                time.monotonic() + _FRED_OBS_TTL_SECONDS,
                [row.copy() for row in sorted_rows],
            )
    return sorted_rows


def trailing_eps(price: dict, sec: dict) -> dict | None:
    """Match one USD price to exactly four contiguous filed diluted-EPS quarters."""
    if price.get("currency") != "USD" or price.get("symbol") != sec.get("ticker"):
        return None
    try:
        price_date = date.fromisoformat(price["as_of"])
        eps = [
            row
            for row in sec["rows"]
            if row["metric"] == "dilutedEps"
            and row["unit"] == "USD/shares"
            and date.fromisoformat(row["filed"]) <= price_date
        ][:4]
        if len(eps) != 4 or eps[0]["periodEnd"] != sec["asOf"]:
            return None
        for recent, earlier in pairwise(eps):
            if (
                date.fromisoformat(recent["periodStart"])
                - date.fromisoformat(earlier["periodEnd"])
            ).days != 1:
                return None
        close = price["bars"][-1]["close"]
        total = sum(row["value"] for row in eps)
        if (
            not math.isfinite(total)
            or not math.isfinite(close)
            or total <= 0
            or close <= 0
        ):
            return None
        return {
            "ticker": sec["ticker"],
            "priceDate": price["as_of"],
            "price": close,
            "eps": total,
            "fromDate": eps[-1]["periodStart"],
            "toDate": eps[0]["periodEnd"],
            "ratio": close / total,
        }
    except (KeyError, TypeError, ValueError, IndexError):
        return None
