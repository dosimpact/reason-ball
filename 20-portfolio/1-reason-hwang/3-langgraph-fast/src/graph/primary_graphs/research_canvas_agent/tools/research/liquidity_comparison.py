"""Compare the same Fed balance proxy with a second stock on matched reporting periods."""

import asyncio
from datetime import date, timedelta
from statistics import StatisticsError, correlation
from typing import Annotated, Literal

from langchain_core.tools import tool
from pydantic import Field

from domains.research_canvas import liquidity
from domains.research_canvas.data import FRED_HOST, ResearchCanvasDataError


def _quarter(day: date) -> int:
    return day.year * 4 + (day.month - 1) // 3


def matched_changes(levels, counterpart, quarters, count):
    indexed = {}
    for row in levels:
        day = date.fromisoformat(row["date"])
        key = _quarter(day) if quarters else day
        indexed[key] = row
    common = sorted(indexed.keys() & counterpart.keys())[-(count + 1) :]
    rows, changes = [], []
    for key in common:
        domestic = indexed[key]
        other = counterpart[key]
        rows.append(
            {
                "date": other["date"],
                "미국 순유동성": domestic["순유동성"],
                "비교 잔액": other["value"],
                "순유동성 관측일": domestic["date"],
            }
        )
    for previous, current, old_key, new_key in zip(rows, rows[1:], common, common[1:]):
        if new_key - old_key != (1 if quarters else timedelta(weeks=1)):
            continue
        changes.append(
            {
                "date": current["date"],
                "직전 기간": previous["date"],
                "미국 순유동성 증감": round(
                    current["미국 순유동성"] - previous["미국 순유동성"], 4
                ),
                "비교 잔액 증감": round(
                    current["비교 잔액"] - previous["비교 잔액"], 4
                ),
            }
        )
    return rows[-count:], changes


@tool
async def compare_liquidity_stocks(
    counterpart: Literal["reserve_balances", "offshore_usd_credit"],
    periods: Annotated[int, Field(ge=2, le=104)] = 26,
) -> dict:
    """Compare US Fed net liquidity with weekly reserve balances or BIS quarterly offshore dollar credit.
    Returns common dated USD billion stocks, signed changes, direction counts and change correlation.
    For BIS use published quarters and the last available Fed observation inside each quarter.
    """
    end = date.today()
    quarters = counterpart == "offshore_usd_credit"
    start = end - timedelta(
        days=(95 if quarters else 7) * (periods + 2) + (365 if quarters else 0)
    )
    codes = ["WALCL", "WDTGAL", "RRPONTSYD"]
    sources = [{"id": c, "url": f"{FRED_HOST}/series/{c}"} for c in codes]
    if quarters:
        sources.append({"id": "BIS-GLI-E2.1", "url": liquidity.BIS_URL})
        other_read = asyncio.to_thread(liquidity._bis, end)
        title = "역외 비은행 달러 신용"
    else:
        sources.append({"id": "WRBWFRBL", "url": f"{FRED_HOST}/series/WRBWFRBL"})
        other_read = asyncio.to_thread(liquidity._fred, "WRBWFRBL", start, end)
        title = "은행 지급준비금 수요일 잔액"
    try:
        assets, treasury, rrp, other = await asyncio.gather(
            *(asyncio.to_thread(liquidity._fred, c, start, end) for c in codes),
            other_read,
        )
        levels, _ = liquidity.net_liquidity(assets, treasury, rrp)
        if quarters:
            keyed = {
                int(r["date"][:4]) * 4 + int(r["date"][-1]) - 1: {
                    "date": r["date"],
                    "value": r["USD 신용 잔액"],
                }
                for r in other
            }
        else:
            keyed = {
                day: {"date": day.isoformat(), "value": value / 1000}
                for day, value in other.items()
            }
    except (ResearchCanvasDataError, KeyError, ValueError) as exc:
        return {
            "status": "source_unavailable",
            "sources": sources,
            "rows": [],
            "error": str(exc)[:240],
        }
    rows, changes = matched_changes(levels, keyed, quarters, periods)
    left = [r["미국 순유동성 증감"] for r in changes]
    right = [r["비교 잔액 증감"] for r in changes]
    try:
        corr = round(correlation(left, right), 4)
    except StatisticsError:
        corr = None
    same = sum(a * b > 0 for a, b in zip(left, right))
    return {
        "status": "ready" if rows else "no_data",
        "title": f"미국 순유동성과 {title}",
        "rows": rows,
        "changes": changes,
        "sources": sources,
        "unit": "십억 USD",
        "asOf": rows[-1]["date"] if rows else None,
        "domesticUpOtherDown": [
            r for r in changes if r["미국 순유동성 증감"] > 0 > r["비교 잔액 증감"]
        ],
        "scopeNote": f"비교 잔액은 {title}. 연속 두 관측 간 변화 {len(changes)}회 중 방향 일치 {same}회. 변화량 상관계수 {corr if corr is not None else '산출 불가'}.",
    }
