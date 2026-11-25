"""Read specialist evidence independently of the canvas layout."""

import asyncio
from typing import Literal

from langchain_core.tools import tool

from domains.research_canvas.kospi import read_kospi_mdd
from domains.research_canvas.positioning import CATEGORIES, CFTC_URL, read_positions

from .fundsmith_holdings import (
    FUNDSMITH_FILED,
    FUNDSMITH_FILING,
    FUNDSMITH_HOLDINGS,
    FUNDSMITH_INFORMATION_TABLE,
    FUNDSMITH_PERIOD,
)


@tool
async def futures_positioning(metal: Literal["gold", "silver", "copper"]) -> dict:
    """Read four recent CFTC COMEX weekly net positions by participant, in contracts."""
    snapshot = await asyncio.to_thread(read_positions, metal)
    return {
        "status": "ready", "unit": "contracts", "sourceUrl": CFTC_URL,
        "comparisonBasis": {
            "rows": {"category": "date", "values": list(CATEGORIES)},
            "changes": {"category": "category", "values": ["변화"]},
        },
        **{key: snapshot[key] for key in ("source", "asOf", "rows", "changes")},
    }


@tool
async def kospi_drawdowns() -> dict:
    """Read annual KOSPI peak-to-subsequent-trough drawdowns with dates and source."""
    snapshot = await asyncio.to_thread(read_kospi_mdd)
    return {
        **{key: snapshot[key] for key in ("status", "source", "sourceUrl", "asOf", "rows", "unavailableYears")},
        "scopeNote": "연도 내 일봉 고점에서 이후 저점까지의 낙폭입니다. 진행 중인 연도는 YTD입니다.",
        "rankingBasis": {"measure": "drawdownPct", "category": "period", "order": "asc", "detail": ["peakDate", "troughDate"]},
        "fieldUnits": {
            "drawdownPct": "%",
            "peakHigh": "지수 포인트",
            "troughLow": "지수 포인트",
            "points": "지수 포인트",
        },
    }


@tool
def fundsmith_filing() -> dict:
    """Read the dated Fundsmith LLP 13F holdings snapshot, with USD values and filing URL."""
    return {
        "periodEnd": FUNDSMITH_PERIOD,
        "filed": FUNDSMITH_FILED,
        "source": FUNDSMITH_FILING,
        "sources": [
            {"id": "SEC EDGAR 신고서", "url": FUNDSMITH_FILING},
            {"id": "SEC EDGAR 보유종목 정보표", "url": FUNDSMITH_INFORMATION_TABLE},
        ],
        "unit": "USD",
        "additiveFields": {"rows": ["valueUSD"]},
        "rankingBasis": {"measure": "valueUSD", "category": "company", "order": "desc"},
        "scopeNote": "분기 말 Form 13F 신고 대상 증권의 보유가치입니다. 펀드 전체 자산이나 수익률은 이 공시 범위에 포함되지 않습니다.",
        "status": "ready",
        "rows": [
            {"company": name, "ticker": ticker, "valueUSD": value}
            for ticker, name, _cusip, value in FUNDSMITH_HOLDINGS
        ],
    }


source_tools = [futures_positioning, kospi_drawdowns, fundsmith_filing]
