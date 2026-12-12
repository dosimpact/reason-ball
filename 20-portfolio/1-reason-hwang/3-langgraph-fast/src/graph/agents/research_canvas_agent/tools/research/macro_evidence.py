"""Observable macro comparisons available independently of any dashboard."""

import asyncio
from datetime import date, timedelta
from typing import Annotated, Literal
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

import httpx
from langchain_core.tools import tool
from pydantic import Field

from domains.research_canvas import liquidity as data
from domains.research_canvas.data import FRED_HOST, ResearchCanvasDataError


@tool
async def read_macro_measure(
    measure: Literal["financial_conditions_components", "implied_equity_premium", "policy_rate_gap"],
    periods: Annotated[int, Field(ge=2, le=52)] = 13,
) -> dict:
    """Read Chicago Fed NFCI contributions (weekly), Damodaran implied ERP (monthly), or US minus Korea policy rates (weekly bp). Each measure is independent."""
    end = date.today()
    if measure == "financial_conditions_components":
        source, url, unit = "Chicago Fed NFCI decomposition", data.NFCI_DECOMPOSITION, "index points"
    elif measure == "implied_equity_premium":
        source, url, unit = "Damodaran implied ERP", data.ERP_URL, "percent"
    else:
        source, url, unit = "Bank of Korea", data.BOK_URL, "basis points"
    sources = [{"id": source, "url": url}]
    try:
        if measure == "financial_conditions_components":
            rows = await asyncio.to_thread(data._nfci, end)
        elif measure == "implied_equity_premium":
            observed = await asyncio.to_thread(data._erp, end)
            rows = [{k: v for k, v in row.items() if k != "S&P 500"} for row in observed]
        else:
            start = end - timedelta(weeks=periods + 2)
            upper, lower, korea = await asyncio.gather(
                asyncio.to_thread(data._fred, "DFEDTARU", start, end),
                asyncio.to_thread(data._fred, "DFEDTARL", start, end),
                asyncio.to_thread(data._bok, end),
            )
            sources.extend({"id": code, "url": f"{FRED_HOST}/series/{code}"}
                           for code in ("DFEDTARU", "DFEDTARL"))
            rows = [{"date": row["date"], "US minus Korea": row["한미 금리차"]}
                    for row in data.weekly(data.policy_gap(upper, lower, korea))]
    except (ResearchCanvasDataError, httpx.HTTPError, KeyError, ValueError, IndexError, ParseError, BadZipFile):
        return {"status": "source_unavailable", "sources": sources, "rows": []}
    return {"status": "ready" if rows else "no_data", "rows": rows[-periods:],
            "title": measure, "asOf": rows[-1]["date"] if rows else None,
            "sources": sources, "unit": unit}


@tool
async def compare_market_strength(
    numerator: Annotated[str, Field(pattern=r"^[A-Z0-9.^=-]{1,24}$")],
    denominator: Annotated[str, Field(pattern=r"^[A-Z0-9.^=-]{1,24}$")],
    weeks: Annotated[int, Field(ge=2, le=156)] = 13,
    view: Literal["ratio", "index_100", "levels"] = "ratio",
    sampling: Literal["daily", "weekly", "monthly"] = "weekly",
) -> dict:
    """Compare two USD-traded instruments by their close-price ratio on common completed sessions. Choose index_100 to show both series rebased to the first common session or levels for both original USD closing prices. Underlying closes exclude distributions. Choose daily for precise divergence dates."""
    end = date.today()
    if numerator == denominator:
        return {"status": "no_data", "reason": "Choose two distinct instruments.", "rows": []}
    sources = [{"id": symbol, "url": f"https://finance.yahoo.com/quote/{symbol}/"}
               for symbol in (numerator, denominator)]
    try:
        history = (weeks * 5 + 10,) if weeks > 16 else ()
        a, b = await asyncio.gather(*(asyncio.to_thread(data._etf, symbol, end, *history)
                                      for symbol in (numerator, denominator)))
    except (ResearchCanvasDataError, httpx.HTTPError):
        return {"status": "source_unavailable", "sources": sources, "rows": []}
    label = f"{numerator} / {denominator}"
    common = [day for day in data.common_dates(a, b) if a[day] > 0 and b[day] > 0]
    if not common:
        return {"status": "no_data", "sources": sources, "rows": []}
    cutoff = common[-1] - timedelta(weeks=weeks)
    dates = [day for day in common if day > cutoff]
    first = dates[0]
    unit = {"ratio": "price ratio", "levels": "USD", "index_100": "기준일=100"}[view]
    rows = []
    for day in dates:
        if view == "ratio":
            values = {label: round(a[day] / b[day], 6)}
        elif view == "levels":
            values = {numerator: a[day], denominator: b[day]}
        else:
            values = {numerator: round(100 * a[day] / a[first], 4),
                      denominator: round(100 * b[day] / b[first], 4)}
        rows.append({"date": day.isoformat(), **values})
    milestones = {}
    if view == "index_100":
        for threshold in (1, 3, 5):
            match = next((r for r in rows if abs(r[numerator] - r[denominator]) >= threshold), None)
            if match:
                milestones[f"처음 {threshold}점 이상 벌어진 거래일"] = match
    if sampling == "weekly":
        rows = data.weekly(rows)
    elif sampling == "monthly":
        rows = list({row["date"][:7]: row for row in rows}.values())
    return {"status": "ready", "title": label, "unit": unit, "sources": sources,
            "rows": rows, "asOf": dates[-1].isoformat(), "firstSession": first.isoformat(),
            "milestones": milestones, "scopeNote":
            f"{first}~{dates[-1]} 공통 완료 거래일 {len(dates)}개. Yahoo Finance 비조정 USD 종가, 분배금 제외."}
