"""Collect a bounded slice of local SEC filings for an exact issuer."""

import asyncio
import re
from datetime import date, timedelta

from domains.sec_tools.collection import collect_company_filings
from domains.sec_tools.tools import SecBffClient
from domains.tenk.sec_client import SecClient, SecReadError

MAX_COLLECTIONS = 2
_COLLECTION_TIMEOUT_SECONDS = 40
_MAX_LOOKBACK_DAYS = 730


def sec_collection_ticker(ticker: str) -> str:
    return ticker.strip().upper().replace(".", "-")


def _since(report_date: str, year: int | None, today: date) -> date:
    oldest = today - timedelta(days=_MAX_LOOKBACK_DAYS)
    if report_date:
        start = date.fromisoformat(report_date)
        if start.isoformat() != report_date or not oldest <= start <= today:
            raise ValueError("Report date is outside the collection window.")
        return start
    if year is not None:
        if not oldest.year <= year <= today.year + 1:
            raise ValueError("Fiscal year is outside the collection window.")
        return max(oldest, date(year - 1, 1, 1))
    return today - timedelta(days=365)


async def _exact_cik(client: SecBffClient, ticker: str) -> str | None:
    response = await client.request("GET", "companies", params={"ticker": ticker, "pageSize": 2})
    rows = response.get("items") if isinstance(response, dict) else None
    if not isinstance(rows, list):
        raise SecReadError("SEC issuer lookup returned an invalid result.")
    if not rows:
        return None
    if len(rows) == 1 and isinstance(rows[0], dict) and rows[0].get("ticker") == ticker:
        cik = rows[0].get("cik")
        if isinstance(cik, str) and re.fullmatch(r"[0-9]{10}", cik):
            return cik
    raise SecReadError("SEC issuer lookup did not resolve one valid CIK.")


async def collect_missing_sec_filings(
    ticker: str, report_date: str = "", year: int | None = None
) -> dict:
    ticker = sec_collection_ticker(ticker)
    base = {"ticker": ticker, "status": "not_collected"}
    if not re.fullmatch(r"[A-Z][A-Z0-9-]{0,9}", ticker):
        return {**base, "reason": "invalid_ticker"}
    try:
        since = _since(report_date, year, date.today()).isoformat()
    except ValueError:
        return {**base, "reason": "period_out_of_scope"}

    base["since"] = since
    collector = SecBffClient(base_url=SecClient().base_url)
    try:
        async with asyncio.timeout(_COLLECTION_TIMEOUT_SECONDS):
            cik = await _exact_cik(collector, ticker)
            if cik is None:
                try:
                    issuer = await collector.request("POST", f"companies/{ticker}/ensure")
                except SecReadError as error:
                    if error.status_code == 404:
                        return {**base, "reason": "issuer_not_found"}
                    raise
                if not isinstance(issuer, dict) or issuer.get("ticker") != ticker:
                    return {**base, "reason": "issuer_not_found"}
                cik = issuer.get("cik")
                if not isinstance(cik, str) or not re.fullmatch(r"[0-9]{10}", cik):
                    return {**base, "reason": "issuer_not_found"}

            completed = await collect_company_filings(
                cik, 2, since, None, client=collector
            )
    except TimeoutError:
        return {**base, "reason": "collection_timeout"}
    except SecReadError:
        return {**base, "reason": "collection_unavailable"}

    return {"ticker": ticker, **completed, "status": "collected"}
