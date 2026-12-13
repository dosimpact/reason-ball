"""Research tools for monthly FRED comparisons and price index changes."""

import asyncio
import re
from datetime import date
from typing import Annotated

from langchain_core.tools import tool
from pydantic import Field

from domains.research_canvas.data import (
    FRED_HOST,
    FRED_MONTHLY_PRICE_INDEXES,
    FRED_UNITS,
    ResearchCanvasDataError,
    read_fred_observations,
)
from domains.research_canvas.fred_series import resolve_series
from domains.research_canvas.monthly_comparison import (
    MonthlyComparisonRequest,
    MonthlyComparisonResult,
    SeriesId,
    _month,
    _month_start,
    _monthly_values,
    read_monthly_comparison,
)

PRICE_LEVEL_TITLE = re.compile(
    r"\b(?:price (?:index|deflator)|index of consumer prices)\b", re.IGNORECASE
)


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

    calendar = [
        _month_start(month).isoformat()[:7]
        for month in range(last - months + 1, last + 1)
    ] if last is not None else []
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
        "calendarMonths": calendar,
        "rows": [year_rows[month] for month in sorted(year_rows)],
        "changes": [month_rows[month] for month in sorted(month_rows)],
        "latest": latest,
        "sources": sources,
        "errors": errors,
        "scopeNote": scope,
    }


@tool(args_schema=MonthlyComparisonRequest)
async def compare_monthly_series(**arguments) -> MonthlyComparisonResult:
    """Build chart-ready rows for a requested monthly trend or comparison of FRED IDs.
    Align common completed calendar months. Choose mean of available observations or
    last observation per month. Use index_100 for different-unit series starting at 100,
    year_over_year for rates against the same month a year earlier, or
    month_over_month for rates against the preceding calendar month.
    Use US_NET_LIQUIDITY for WALCL less TGA and ON RRP, observed weekly.
    The changes dataset records last source dates and counts in each month.
    """
    return await read_monthly_comparison(MonthlyComparisonRequest.model_validate(arguments))
