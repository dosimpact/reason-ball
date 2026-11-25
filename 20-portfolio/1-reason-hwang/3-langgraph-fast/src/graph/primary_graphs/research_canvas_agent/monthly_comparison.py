"""Align published economic series by calendar month for reproducible comparisons."""

import asyncio
from collections import defaultdict
from datetime import date
from statistics import fmean
from typing import Annotated, Literal

from langchain_core.tools import tool
from pydantic import Field

from domains.research_canvas import liquidity
from domains.research_canvas.data import (
    FRED_HOST,
    FRED_UNITS,
    ResearchCanvasDataError,
    read_fred_observations,
)
from domains.research_canvas.fred_series import resolve_series


def _month(day: str) -> int:
    return int(day[:4]) * 12 + int(day[5:7]) - 1


def _month_start(month: int) -> date:
    return date(month // 12, month % 12 + 1, 1)


def _monthly_values(observations, aggregation):
    groups = defaultdict(list)
    for row in observations:
        groups[_month(row["date"])].append(row)
    return {
        month: (
            rows[-1]["value"]
            if aggregation == "last"
            else fmean(r["value"] for r in rows),
            rows[-1]["date"],
            len(rows),
        )
        for month, rows in groups.items()
    }


def aligned_months(series, months, aggregation, transform, end):
    indexed = {
        code: _monthly_values(rows, aggregation) for code, rows in series.items()
    }
    common = sorted(set.intersection(*(set(data) for data in indexed.values())))
    if not common:
        return [], []
    last = min(common[-1], _month(end.isoformat()) - 1)
    eligible = [m for m in common if last - months < m <= last]
    if not eligible:
        return [], []
    base = eligible[0]
    rendered, detail = [], []
    for month in eligible:
        row = {"date": _month_start(month).isoformat()[:7]}
        dates = {"date": row["date"]}
        for code, data in indexed.items():
            value, observed, count = data[month]
            if transform in ("index_100", "year_over_year"):
                baseline = data.get(base if transform == "index_100" else month - 12)
                if not baseline or baseline[0] <= 0:
                    break
                value = 100 * (
                    value / baseline[0] - (1 if transform == "year_over_year" else 0)
                )
            row[code] = round(value, 5)
            dates[f"{code} 마지막 관측일"] = observed
            dates[f"{code} 관측 수"] = count
        if len(row) == len(series) + 1:
            rendered.append(row)
            detail.append(dates)
    return rendered, detail


SeriesId = Annotated[str, Field(pattern=r"^[A-Z0-9_-]{1,50}$")]


@tool
async def compare_monthly_series(
    series_ids: Annotated[list[SeriesId], Field(min_length=1, max_length=3)],
    months: Annotated[int, Field(ge=2, le=60)] = 24,
    aggregation: Literal["mean", "last"] = "mean",
    transform: Literal["levels", "index_100", "year_over_year"] = "levels",
) -> dict:
    """Build chart-ready rows for a requested monthly trend or comparison of FRED IDs.
    Align common completed calendar months. Choose mean of available observations or
    last observation per month. Use index_100 for different-unit series starting at 100,
    or year_over_year for rates computed against the same month a year earlier.
    Use US_NET_LIQUIDITY for WALCL less TGA and ON RRP, observed weekly.
    The changes dataset records last source dates and counts in each month.
    """
    codes = list(dict.fromkeys(series_ids))
    end = date.today()
    start = _month_start(
        _month(end.isoformat())
        - months
        - (12 if transform == "year_over_year" else 0)
        - 2
    )
    proxy = "US_NET_LIQUIDITY"
    components = ("WALCL", "WDTGAL", "RRPONTSYD")

    async def read(code):
        if code == proxy:
            series = await asyncio.gather(
                *(
                    asyncio.to_thread(liquidity._fred, item, start, end)
                    for item in components
                )
            )
            levels, _ = liquidity.net_liquidity(*series)
            return "Billions of USD", [
                {"date": row["date"], "value": row["순유동성"]} for row in levels
            ]
        unit = FRED_UNITS.get(code)
        if not unit:
            metadata = await asyncio.to_thread(resolve_series, code)
            unit = metadata.get("unit")
        if not unit:
            raise ResearchCanvasDataError(f"{code} 단위를 확인할 수 없습니다.")
        rows = await asyncio.to_thread(read_fred_observations, code, start)
        return unit, rows

    source_codes = dict.fromkeys(
        item for code in codes for item in (components if code == proxy else (code,))
    )
    sources = [
        {"id": code, "url": f"{FRED_HOST}/series/{code}"} for code in source_codes
    ]
    adjustments = {}
    if len(codes) > 1 and transform == "year_over_year":
        metadata = await asyncio.gather(*(asyncio.to_thread(resolve_series, code) for code in codes if code != proxy))
        adjustments = {code: item["seasonalAdjustment"]
                       for code, item in zip((c for c in codes if c != proxy), metadata)
                       if item.get("seasonalAdjustment")}
        if len(set(adjustments.values())) > 1:
            return {"status": "incompatible_series", "rows": [], "sources": sources,
                    "seasonalAdjustment": adjustments,
                    "reason": "Seasonal adjustment differs. Verify matching SA or NSA series and retry, or discuss the difference explicitly."}
    try:
        data = await asyncio.gather(*(read(code) for code in codes))
    except ResearchCanvasDataError as exc:
        return {
            "status": "source_unavailable",
            "error": str(exc),
            "sources": sources,
            "rows": [],
        }
    units = {code: unit for code, (unit, _) in zip(codes, data)}
    rows, details = aligned_months(
        {code: values for code, (_, values) in zip(codes, data)},
        months,
        aggregation,
        transform,
        end,
    )
    if transform != "levels":
        units = dict.fromkeys(
            codes, "%" if transform == "year_over_year" else "기준월=100"
        )
    method = (
        "월 마지막 관측값" if aggregation == "last" else "월내 유효 관측값의 산술평균"
    )
    transforms = {
        "levels": "원 단위",
        "index_100": "첫 공통 월을 100으로 환산",
        "year_over_year": "전년 같은 달 대비 증감률",
    }
    unit = next(iter(units.values())) if len(set(units.values())) == 1 else None
    comparisons = {}
    if len(codes) == 2 and rows:
        left, right = codes
        if units[left] == units[right] and transform in ("index_100", "year_over_year"):
            widest = max(rows, key=lambda row: abs(row[left] - row[right]))
            comparisons["largestAbsoluteGap"] = {
                **widest,
                "leftMinusRight": round(widest[left] - widest[right], 5),
            }
        comparisons["oppositeDirections"] = [
            {
                "date": row["date"],
                "previousMonth": previous["date"],
                left: round(row[left] - previous[left], 5),
                right: round(row[right] - previous[right], 5),
            }
            for previous, row in zip(rows, rows[1:])
            if _month(row["date"]) - _month(previous["date"]) == 1
            and (row[left] - previous[left]) * (row[right] - previous[right]) < 0
        ]
    summary = f"{method} · {transforms[transform]} · 종료된 공통 관측월 {len(rows)}개."
    if rows:
        summary += (
            f" {rows[0]['date']} → {rows[-1]['date']}: "
            + "; ".join(
                f"{code} {rows[0][code]:,.3f} → {rows[-1][code]:,.3f} {units[code]}"
                for code in codes
            )
            + "."
        )
    if gap := comparisons.get("largestAbsoluteGap"):
        summary += f" 절댓값 최대 격차는 {gap['date']}, {left} − {right} = {gap['leftMinusRight']:+,.3f}점."
    return {
        "status": "ready" if rows else "no_data",
        "comparisons": comparisons,
        "seasonalAdjustment": adjustments,
        "title": " · ".join(codes),
        "asOf": rows[-1]["date"] if rows else None,
        "unit": unit,
        "fieldUnits": units,
        "rows": rows,
        "changes": details,
        "sources": sources,
        "scopeNote": summary,
    }
