"""Read specialist evidence independently of the canvas layout."""

import asyncio
from typing import Annotated, Literal

from pydantic import Field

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


Participant = Literal["Managed Money", "Other Reportables", "Nonreportables", "Producer/Merchant", "Swap Dealers"]
_CONTRACT = {"gold": ("100 트로이온스", "precious/gold"), "silver": ("5,000 트로이온스", "precious/silver"),
             "copper": ("25,000 파운드", "base/copper")}


@tool
async def futures_positioning(metal: Literal["gold", "silver", "copper"],
                             weeks: Annotated[int, Field(ge=2, le=52)] = 4,
                             participants: list[Participant] | None = None) -> dict:
    """Read 2–52 weekly CFTC COMEX reports in contracts, including gross long/short/net, week-by-week and full-window changes."""
    snapshot = await asyncio.to_thread(read_positions, metal, weeks)
    names = list(dict.fromkeys(participants or CATEGORIES))
    size, path = _CONTRACT[metal]
    note = f"{metal} 표준 COMEX 선물 한 계약은 {size}. {snapshot['asOf']} 기준, 단위 계약."
    for dataset in ("gross", "changes", "windowChanges"):
        snapshot[dataset] = [r for r in snapshot[dataset] if r["category"] in names]
    for dataset in ("rows", "weeklyChanges"):
        snapshot[dataset] = [{k: v for k, v in row.items() if k in ("date", "previousDate") or k in names}
                             for row in snapshot[dataset]]
    if len(names) == 1 and snapshot["gross"]:
        r = snapshot["gross"][-1]
        note += f" {r['category']} 롱 {r['long']:,} − 숏 {r['short']:,} = 순포지션 {r['net']:+,}계약."
    if len(names) == 2:
        for r in snapshot["weeklyChanges"]:
            product = r[names[0]] * r[names[1]]
            r["방향"] = "반대" if product < 0 else "동일" if product > 0 else "변화 없음 포함"
        note += " " + ", ".join(f"{r['date']} {r['방향']}" for r in snapshot["weeklyChanges"]) + "."
    return {
        "status": "ready", "unit": "contracts", "sourceUrl": CFTC_URL, "scopeNote": note,
        "sources": [{"id":"CFTC", "url":CFTC_URL}, {"id":"CME 계약 명세","url":f"https://www.cmegroup.com/markets/metals/{path}/specs"}],
        "comparisonBasis": {
            "rows": {"category": "date", "values": names},
            "changes": {"category": "category", "values": ["변화"]},
        },
        **{key: snapshot[key] for key in ("source", "asOf", "rows", "changes", "weeklyChanges", "gross", "windowChanges")},
    }


@tool
async def kospi_drawdowns() -> dict:
    """Read KOSPI annual drawdowns, durations, price returns, event records and provider coverage."""
    snapshot = await asyncio.to_thread(read_kospi_mdd)
    return {
        **snapshot,
        "scopeNote": (
            "연도 내 장중 고가에서 이후 거래일의 장중 저가까지의 낙폭입니다. "
            "연간 가격수익률은 첫·마지막 관측 종가를 비교하며 진행 중인 연도는 YTD입니다. "
            "경과 거래일은 공급자 일봉 행 기준이며 공식 거래 달력과 별도로 대조하지 않았습니다."
        ),
        "rankingBasis": {"measure": "drawdownPct", "category": "period", "order": "asc", "detail": ["peakDate", "troughDate"]},
        "fieldUnits": {
            "drawdownPct": "%",
            "annualReturnPct": "%",
            "sessions": "거래일",
            "days": "달력일",
            "peakHigh": "지수 포인트",
            "troughLow": "지수 포인트",
            "points": "지수 포인트",
        },
    }


@tool
def fundsmith_filing() -> dict:
    """Read the dated Fundsmith LLP 13F holdings snapshot, with USD values and filing URL."""
    values = sorted((entry[3] for entry in FUNDSMITH_HOLDINGS), reverse=True)
    total = sum(values)
    summary = [{"count": count, "subtotal": sum(values[:count]), "remainder": total - sum(values[:count]),
                "percent": round(100 * sum(values[:count]) / total, 4)}
               for count in (1, 5, 10)]
    return {
        "rankingSummary": summary, "totalValueUSD": total, "secondThroughFifthUSD": sum(values[1:5]),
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
