"""Model-free SEC, FRED and company search routes for Research Canvas OpenUI queries."""

import asyncio
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Response

from domains.research_canvas.commodity_prices import read_commodity_prices
from domains.research_canvas.data import (
    ResearchCanvasDataError,
    read_fred,
    read_sec,
    search_symbols,
)
from domains.research_canvas.kospi import read_kospi_mdd
from domains.research_canvas.monthly_comparison import (
    MonthlyComparisonRequest,
    MonthlyComparisonResult,
    read_monthly_comparison,
)
from domains.research_canvas.positioning import read_positions

router = APIRouter(tags=["research-canvas"])


async def _query(response: Response, read, value: str):
    response.headers["Cache-Control"] = "no-store"
    try:
        return await read(value)
    except ResearchCanvasDataError as error:
        raise HTTPException(error.status, str(error)) from error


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
