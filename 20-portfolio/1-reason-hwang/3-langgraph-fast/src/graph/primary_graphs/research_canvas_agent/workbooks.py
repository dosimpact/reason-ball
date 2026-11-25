"""Select a reference workbook on a new canvas and compose its editable sections."""

import re
from collections.abc import Awaitable, Callable
from datetime import date
from typing import Literal

from .industry_programs import oil_industry_overview, tiger_cub_overview
from .kospi_mdd import kospi_overview
from .market_programs import business_cycle, metal_positions, volume_levels

Workbook = Literal["liquidity", "volume", "positions", "oil", "tiger", "cycle", "mdd"]


async def workbook_stages(
    name: Workbook,
    question: str,
    ticker: str | None,
    *,
    extended_charts: bool,
    read_tool: Callable[[str, Callable[[], Awaitable[dict]]], Awaitable[dict]],
):
    if name == "liquidity":
        from domains.research_canvas.liquidity import load_liquidity_sources

        from .liquidity_program import liquidity_stages

        today = date.today()
        sources = await read_tool(
            "글로벌 유동성 데이터 조회", lambda: load_liquidity_sources(today)
        )
        return liquidity_stages(sources, today, extended_charts=extended_charts)
    if name == "volume":
        symbol = re.search(r"\b(?:\d{6}\.(?:KS|KQ)|[A-Z]{1,5})\b", question)
        return volume_levels(ticker or (symbol[0] if symbol else "005930.KS"))
    builders = {
        "positions": metal_positions,
        "cycle": business_cycle,
        "oil": oil_industry_overview,
        "tiger": tiger_cub_overview,
        "mdd": kospi_overview,
    }
    return builders[name]()
