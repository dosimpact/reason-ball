"""Compare monthly ETF price returns conditional on a macroeconomic series."""

import asyncio
from datetime import date, timedelta
from typing import Annotated, Literal

from langchain_core.tools import tool
from pydantic import Field

from domains.research_canvas import liquidity
from domains.research_canvas.data import (
    FRED_HOST,
    ResearchCanvasDataError,
    read_fred_observations,
)


def _month(day):
    return day.year * 12 + day.month - 1


def monthly_return_rows(left, right, macro, end, months):
    prices = {}
    for day in sorted(left.keys() & right.keys()):
        if day < end and left[day] > 0 and right[day] > 0:
            prices[_month(day)] = (day, left[day], right[day])
    macro_last = {}
    for row in macro:
        day = date.fromisoformat(row["date"])
        if day < end:
            macro_last[_month(day)] = (day, row["value"])
    common = sorted(prices.keys() & macro_last.keys())
    rows = []
    if not common:
        return rows
    for m in common:
        if m <= common[-1] - months or m - 1 not in prices or m - 1 not in macro_last:
            continue
        day, a, b = prices[m]
        _, prev_a, prev_b = prices[m - 1]
        a_return, b_return = (a / prev_a - 1) * 100, (b / prev_b - 1) * 100
        rows.append(
            {
                "date": day.isoformat()[:7],
                "가격 관측일": day.isoformat(),
                "거시 관측일": macro_last[m][0].isoformat(),
                "거시 지표 변화": round(macro_last[m][1] - macro_last[m - 1][1], 5),
                "대상 수익률": round(a_return, 4),
                "비교 수익률": round(b_return, 4),
                "상대성과 (%p)": round(a_return - b_return, 4),
            }
        )
    return rows


@tool
async def compare_conditional_monthly_returns(
    numerator: Annotated[str, Field(pattern=r"^[A-Z0-9.^=-]{1,24}$")],
    benchmark: Annotated[str, Field(pattern=r"^[A-Z0-9.^=-]{1,24}$")],
    condition_series: Annotated[str, Field(pattern=r"^[A-Z0-9_-]{1,50}$")],
    change: Literal["up", "down"] = "up",
    months: Annotated[int, Field(ge=2, le=60)] = 24,
) -> dict:
    """Compare USD ETF monthly price returns when a FRED index rises/falls month over month.
    Rows include all common completed months, conditional matches appear in changes. Relative return is the difference in percentage points."""
    end = date.today().replace(day=1)
    sources = [
        {"id": ticker, "url": f"https://finance.yahoo.com/quote/{ticker}/history/"}
        for ticker in (numerator, benchmark)
    ]
    sources.append(
        {"id": condition_series, "url": f"{FRED_HOST}/series/{condition_series}"}
    )
    try:
        left, right, macro = await asyncio.gather(
            *(
                asyncio.to_thread(liquidity._etf, sym, end, months * 24 + 60)
                for sym in (numerator, benchmark)
            ),
            asyncio.to_thread(
                read_fred_observations,
                condition_series,
                end - timedelta(days=(months + 3) * 31),
            ),
        )
    except ResearchCanvasDataError as exc:
        return {
            "status": "source_unavailable",
            "error": str(exc),
            "rows": [],
            "sources": sources,
        }
    rows = monthly_return_rows(left, right, macro, end, months)
    hits = [
        row for row in rows if row["거시 지표 변화"] * (1 if change == "up" else -1) > 0
    ]
    weaker = sum(row["상대성과 (%p)"] < 0 for row in hits)
    title = f"{condition_series} 방향과 {numerator}·{benchmark}의 월별 가격수익률"
    direction = "상승" if change == "up" else "하락"
    return {
        "status": "ready" if rows else "no_data",
        "sources": sources,
        "rows": rows,
        "changes": hits,
        "asOf": rows[-1]["date"] if rows else None,
        "title": title,
        "fieldUnits": {
            "대상 수익률": "%",
            "비교 수익률": "%",
            "상대성과 (%p)": "%p",
            "거시 지표 변화": "원계열 단위",
        },
        "scopeNote": f"공통 완료월 {len(rows)}개 중 {condition_series} {direction} {len(hits)}개월. "
        f"그 중 {numerator}의 수익률이 {benchmark}보다 낮은 달은 {weaker}개. "
        "월말의 마지막 공통 거래일 USD 종가 기준. 분배금 제외.",
    }
