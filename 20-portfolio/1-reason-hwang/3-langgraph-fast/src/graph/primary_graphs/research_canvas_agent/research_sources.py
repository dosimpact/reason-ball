"""Read specialist evidence independently of the canvas layout."""

import asyncio
from typing import Literal

from langchain_core.tools import tool

from domains.research_canvas.kospi import read_kospi_mdd
from domains.research_canvas.positioning import read_positions

from .fundsmith_holdings import (
    FUNDSMITH_FILED,
    FUNDSMITH_FILING,
    FUNDSMITH_HOLDINGS,
    FUNDSMITH_PERIOD,
)


@tool
async def futures_positioning(metal: Literal["gold", "silver", "copper"]) -> dict:
    """Read four recent CFTC COMEX weekly net positions by participant, in contracts."""
    snapshot = await asyncio.to_thread(read_positions, metal)
    return {"status": "ready", "unit": "contracts", **{key: snapshot[key] for key in ("source", "asOf", "rows", "changes")}}


@tool
async def kospi_drawdowns() -> dict:
    """Read annual KOSPI peak-to-subsequent-trough drawdowns with dates and source."""
    snapshot = await asyncio.to_thread(read_kospi_mdd)
    return {key: snapshot[key] for key in ("status", "source", "sourceUrl", "asOf", "rows", "unavailableYears")}


@tool
def fundsmith_filing() -> dict:
    """Read the dated Fundsmith LLP 13F holdings snapshot, with USD values and filing URL."""
    return {
        "periodEnd": FUNDSMITH_PERIOD,
        "filed": FUNDSMITH_FILED,
        "source": FUNDSMITH_FILING,
        "status": "ready",
        "rows": [
            {"company": name, "ticker": ticker, "valueUSD": value}
            for ticker, name, _cusip, value in FUNDSMITH_HOLDINGS
        ],
    }


source_tools = [futures_positioning, kospi_drawdowns, fundsmith_filing]
