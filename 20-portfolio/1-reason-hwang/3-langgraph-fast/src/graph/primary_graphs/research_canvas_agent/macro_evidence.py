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
    weeks: Annotated[int, Field(ge=2, le=16)] = 13,
) -> dict:
    """Compare two USD-traded instruments by their close-price ratio on common completed sessions. A rising ratio means the numerator outperformed, not that either price rose."""
    end = date.today()
    if numerator == denominator:
        return {"status": "no_data", "reason": "Choose two distinct instruments.", "rows": []}
    sources = [{"id": symbol, "url": f"https://finance.yahoo.com/quote/{symbol}/"}
               for symbol in (numerator, denominator)]
    try:
        a, b = await asyncio.gather(*(asyncio.to_thread(data._etf, symbol, end)
                                      for symbol in (numerator, denominator)))
    except (ResearchCanvasDataError, httpx.HTTPError):
        return {"status": "source_unavailable", "sources": sources, "rows": []}
    label = f"{numerator} / {denominator}"
    rows = data.weekly(data.ratio(a, b, label))[-weeks:]
    return {"status": "ready" if rows else "no_data", "title": label, "unit": "price ratio",
            "rows": rows, "asOf": rows[-1]["date"] if rows else None,
            "sources": sources}
