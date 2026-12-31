"""Model-free SEC, FRED and company search routes for Research Canvas OpenUI queries."""

import asyncio
import os
import re
from html import escape
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Response
from fastapi.responses import HTMLResponse

from domains.research_canvas.commodity_prices import read_commodity_prices
from domains.research_canvas.data import (
    ResearchCanvasDataError,
    read_fred,
    read_sec,
    search_symbols,
)
from domains.research_canvas.derived_series import (
    DerivedSeriesRequest,
    read_derived_series,
)
from domains.research_canvas.kospi import read_kospi_mdd
from domains.research_canvas.monthly_comparison import (
    MonthlyComparisonRequest,
    MonthlyComparisonResult,
    read_monthly_comparison,
)
from domains.research_canvas.positioning import read_positions
from domains.research_canvas.skill_catalog import SkillSummary, list_skills
from graph.agents.research_canvas_agent import ValuationRequest, value_scenario

router = APIRouter(tags=["research-canvas"])


async def _query(response: Response, read, value: str):
    response.headers["Cache-Control"] = "no-store"
    try:
        return await read(value)
    except ResearchCanvasDataError as error:
        raise HTTPException(error.status, str(error)) from error


@router.get("/valuation")
def valuation(response: Response, request: Annotated[ValuationRequest, Query()]):
    response.headers["Cache-Control"] = "no-store"
    return value_scenario(request)


@router.get("/skills")
def skills() -> list[SkillSummary]:
    return list_skills()


@router.get("/sec")
async def sec(
    response: Response,
    ticker: Annotated[str, Query(pattern=r"^[A-Za-z0-9.\-]{1,40}$")],
    overview: bool = False,
):
    if overview:
        response.headers["Cache-Control"] = "no-store"
        return await read_sec(ticker, overview=True)
    return await _query(response, read_sec, ticker)


async def _fred(series: str):
    return await asyncio.to_thread(read_fred, series)


@router.get("/fred")
async def fred(
    response: Response, series: Annotated[str, Query(pattern=r"^[A-Za-z0-9_]{1,80}$")]
):
    return await _query(response, _fred, series)


@router.get("/fred-monthly-comparison")
async def fred_monthly_comparison(
    response: Response, request: Annotated[MonthlyComparisonRequest, Query()],
) -> MonthlyComparisonResult:
    response.headers["Cache-Control"] = "no-store"
    return await read_monthly_comparison(request)


@router.get("/derived-series")
async def derived_series(
    response: Response, request: Annotated[DerivedSeriesRequest, Query()],
) -> dict:
    response.headers["Cache-Control"] = "no-store"
    return await read_derived_series(request)


@router.get("/symbols")
async def symbols(
    response: Response, q: Annotated[str, Query(min_length=1, max_length=120)]
):
    return await _query(response, search_symbols, q)


@router.get("/kospi-mdd")
async def kospi_mdd(response: Response):
    response.headers["Cache-Control"] = "no-store"
    try:
        return await asyncio.to_thread(read_kospi_mdd)
    except ResearchCanvasDataError as error:
        raise HTTPException(error.status, str(error)) from error


@router.get("/positions")
async def positions(response: Response, metal: Literal["gold", "silver", "copper"]):
    response.headers["Cache-Control"] = "no-store"
    try:
        return await asyncio.to_thread(read_positions, metal)
    except ResearchCanvasDataError as error:
        raise HTTPException(error.status, str(error)) from error


@router.get("/commodity-prices")
async def commodity_prices(
    response: Response,
    series: Annotated[str, Query(min_length=1, max_length=48)],
    count: Annotated[int, Query(ge=2, le=120)],
    indexed: bool = False,
):
    response.headers["Cache-Control"] = "no-store"
    try:
        return await asyncio.to_thread(read_commodity_prices, series, count, indexed)
    except ResearchCanvasDataError as error:
        raise HTTPException(error.status, str(error)) from error


@router.get("/sec-pilot-evidence", response_class=HTMLResponse)
def sec_pilot_evidence(
    generationId: Annotated[str, Query(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}$")],
    evidenceId: Annotated[str, Query(min_length=1, max_length=1024)],
):
    from domains.sec_modeling.lexical_pilot import PilotUnavailable, evidence
    from domains.sec_modeling.store import GraphStore

    if generationId != os.getenv("SEC_LEXICAL_PILOT_GENERATION"):
        raise HTTPException(404, "Pilot evidence not found")
    graph = GraphStore()
    try:
        item = evidence(graph, generationId, evidenceId)
    except PilotUnavailable as error:
        raise HTTPException(404, str(error)) from error
    finally:
        graph.close()
    title = escape(f"{item['ticker']} · {item['form']} · Item {item['itemCode']}")
    text = escape(item["text"])
    filing = escape(item["filingDate"])
    source = item["sourceUrl"]
    link = f'<a href="{escape(source, quote=True)}">SEC original filing</a>' if source.startswith(
        "https://www.sec.gov/Archives/"
    ) else ""
    return HTMLResponse(
        f'<!doctype html><html lang="en"><meta charset="utf-8"><title>{title}</title>'
        f'<main><h1>{title}</h1><p>{filing} · {link}</p><pre style="white-space:pre-wrap">{text}</pre></main></html>',
        headers={"Cache-Control": "no-store", "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'"},
    )


@router.get("/sec-pilot-availability")
def sec_pilot_availability(response: Response) -> dict[str, bool]:
    from neo4j.exceptions import DriverError, Neo4jError
    from domains.sec_modeling.lexical_pilot import GENERATION
    from domains.sec_modeling.store import GraphStore

    response.headers["Cache-Control"] = "no-store"
    generation = os.getenv("SEC_LEXICAL_PILOT_GENERATION", "")
    mode = os.getenv("SEC_LEXICAL_PILOT_MODE", "B")
    if not re.fullmatch(GENERATION, generation) or mode not in {"A", "B", "C"}:
        return {"available": False}
    graph = GraphStore()
    try:
        manifest = graph.records(f"sec-pilot:{generation}", "PilotManifest")
        available = bool(
            manifest and manifest[0].get("chunks", 0) > 0 and (mode != "C" or manifest[0].get("structured"))
        )
        return {"available": available}
    except (DriverError, Neo4jError):
        return {"available": False}
    finally:
        graph.close()
