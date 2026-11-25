"""Align published economic series by calendar month for reproducible comparisons."""

import asyncio
import re
from collections import defaultdict
from datetime import date
from itertools import pairwise
from statistics import fmean
from typing import Annotated, Literal

from langchain_core.tools import tool
from pydantic import Field

from domains.research_canvas import liquidity
from domains.research_canvas.data import (
    FRED_HOST,
    FRED_MONTHLY_PRICE_INDEXES,
    FRED_UNITS,
    ResearchCanvasDataError,
    read_fred_observations,
)
from domains.research_canvas.fred_series import resolve_series

RATE_LAGS = {"month_over_month": 1, "year_over_year": 12}
PRICE_LEVEL_TITLE = re.compile(
    r"\b(?:price (?:index|deflator)|index of consumer prices)\b", re.IGNORECASE
)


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
            if transform == "index_100" or transform in RATE_LAGS:
                baseline = data.get(
                    base if transform == "index_100" else month - RATE_LAGS[transform]
                )
                if not baseline or baseline[0] <= 0:
                    break
                value = 100 * value / baseline[0]
                if transform in RATE_LAGS:
                    value -= 100
            row[code] = round(value, 5)
            dates[f"{code} 마지막 관측일"] = observed
            dates[f"{code} 관측 수"] = count
        if len(row) == len(series) + 1:
            rendered.append(row)
            detail.append(dates)
    return rendered, detail


SeriesId = Annotated[str, Field(pattern=r"^[A-Z0-9_-]{1,50}$")]


def _index_rate(monthly, month, lag):
    current = monthly.get(month)
    baseline = monthly.get(month - lag)
    if current and baseline and current[0] > 0 and baseline[0] > 0:
        return round(100 * (current[0] / baseline[0] - 1), 5)
    return None


def _price_index_metadata(code):
    if code in FRED_MONTHLY_PRICE_INDEXES:
        return {
            "title": FRED_MONTHLY_PRICE_INDEXES[code][0],
            "seasonalAdjustment": "Seasonally Adjusted",
        }
    if code in FRED_UNITS and not FRED_UNITS[code].casefold().startswith("index"):
        return {}
    metadata = resolve_series(code)
    if (
        metadata.get("frequency", "").casefold() == "monthly"
        and metadata.get("unit", "").casefold().startswith("index")
        and PRICE_LEVEL_TITLE.search(metadata.get("title", ""))
        and "diffusion" not in metadata["title"].casefold()
    ):
        return metadata
    return {}


@tool
async def calculate_monthly_index_changes(
    series_ids: Annotated[list[SeriesId], Field(min_length=1, max_length=8)],
    months: Annotated[int, Field(ge=2, le=60)] = 24,
) -> dict:
    """Compute non-annualized YoY and MoM rates for monthly FRED price indexes.

    Use the seasonally adjusted CPIAUCSL, CPILFESL, PCEPI, PCEPILFE and PPIFIS
    for US headline CPI, core CPI, headline PCE, core PCE and final-demand PPI.
    Use verified monthly price index IDs for other measures. Pass price levels
    only. Probability, rates and breakeven spreads must be read separately.
    The rows dataset is YoY and changes is MoM. Latest values preserve each
    series's own observation date and provide rates for the prior calendar
    month when available. Missing baselines produce null rates, with no
    substitutions. Seasonal adjustment can differ across selected series.
    """
    codes = list(dict.fromkeys(series_ids))
    end = date.today()
    start = _month_start(_month(end.isoformat()) - months - 14)

    def read(code):
        metadata = _price_index_metadata(code)
        if not metadata:
            return {}, {}, "FRED의 월별 지수 메타데이터를 확인할 수 없습니다."
        try:
            observed = read_fred_observations(code, start)
        except ResearchCanvasDataError as exc:
            return metadata, {}, str(exc)
        monthly = _monthly_values(
            (row for row in observed if row["date"] <= end.isoformat()), "last"
        )
        return metadata, monthly, None if monthly else "조회 기간에 월별 관측값이 없습니다."

    inputs = await asyncio.gather(*(asyncio.to_thread(read, code) for code in codes))
    last = max((max(monthly) for _, monthly, _ in inputs if monthly), default=None)
    year_rows: dict[int, dict] = {}
    month_rows: dict[int, dict] = {}
    latest, sources, errors = [], [], {}
    for code, (metadata, monthly, error) in zip(codes, inputs, strict=True):
        title = metadata.get("title", code)
        sources.append({"id": code, "title": title, "url": f"{FRED_HOST}/series/{code}"})
        if error:
            errors[code] = error
        if not monthly or last is None:
            continue
        for month in monthly:
            if month < last - months + 1:
                continue
            for rows, lag in ((year_rows, 12), (month_rows, 1)):
                if (rate := _index_rate(monthly, month, lag)) is not None:
                    rows.setdefault(month, {"date": _month_start(month).isoformat()[:7]})[code] = rate
        current = max(monthly)
        previous = monthly.get(current - 1)
        latest.append({
            "seriesId": code,
            "title": title,
            "date": monthly[current][1],
            "yearOverYear": _index_rate(monthly, current, 12),
            "monthOverMonth": _index_rate(monthly, current, 1),
            "previousDate": previous[1] if previous else None,
            "previousYearOverYear": _index_rate(monthly, current - 1, 12),
            "previousMonthOverMonth": _index_rate(monthly, current - 1, 1),
            "seasonalAdjustment": metadata.get("seasonalAdjustment"),
        })

    scope = (
        "FRED 월별 지수의 전년 동월·전월 대비 변화율입니다. 각 지표의 최신 관측월은 "
        "발표 일정에 따라 다를 수 있습니다. 전월비는 비연율이며 기준월이 비어 있으면 "
        "해당 변화율을 표시할 수 없습니다. FRED의 최신 개정값을 사용합니다."
    )
    if errors:
        scope += " 조회 불가: " + ", ".join(errors) + "."
    return {
        "status": "ready" if latest else "source_unavailable" if errors else "no_data",
        "title": "월별 물가 지수 변화율",
        "unit": "%",
        "fieldUnits": dict.fromkeys(codes, "%"),
        "asOf": _month_start(last).isoformat()[:7] if last is not None else None,
        "rows": [year_rows[month] for month in sorted(year_rows)],
        "changes": [month_rows[month] for month in sorted(month_rows)],
        "latest": latest,
        "sources": sources,
        "errors": errors,
        "scopeNote": scope,
    }


@tool
async def compare_monthly_series(
    series_ids: Annotated[list[SeriesId], Field(min_length=1, max_length=3)],
    months: Annotated[int, Field(ge=2, le=60)] = 24,
    aggregation: Literal["mean", "last"] = "mean",
    transform: Literal["levels", "index_100", "year_over_year", "month_over_month"] = "levels",
) -> dict:
    """Build chart-ready rows for a requested monthly trend or comparison of FRED IDs.
    Align common completed calendar months. Choose mean of available observations or
    last observation per month. Use index_100 for different-unit series starting at 100,
    year_over_year for rates against the same month a year earlier, or
    month_over_month for rates against the preceding calendar month.
    Use US_NET_LIQUIDITY for WALCL less TGA and ON RRP, observed weekly.
    The changes dataset records last source dates and counts in each month.
    """
    codes = list(dict.fromkeys(series_ids))
    end = date.today()
    start = _month_start(
        _month(end.isoformat())
        - months
        - RATE_LAGS.get(transform, 0)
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
    if len(codes) > 1 and transform in RATE_LAGS:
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
            codes, "%" if transform in RATE_LAGS else "기준월=100"
        )
    method = (
        "월 마지막 관측값" if aggregation == "last" else "월내 유효 관측값의 산술평균"
    )
    transforms = {
        "levels": "원 단위",
        "index_100": "첫 공통 월을 100으로 환산",
        "year_over_year": "전년 같은 달 대비 증감률",
        "month_over_month": "직전 달 대비 증감률",
    }
    unit = next(iter(units.values())) if len(set(units.values())) == 1 else None
    comparisons = {}
    if len(codes) == 2 and rows:
        left, right = codes
        if units[left] == units[right] and transform != "levels":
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
            for previous, row in pairwise(rows)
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
