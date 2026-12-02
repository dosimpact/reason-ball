"""Read and align a bounded comparison of published economic observations."""

import asyncio
from collections import defaultdict
from datetime import date
from itertools import pairwise
from statistics import fmean
from typing import Annotated, Literal, NotRequired

from pydantic import BaseModel, ConfigDict, Field
from typing_extensions import TypedDict

from . import liquidity
from .data import FRED_HOST, FRED_UNITS, ResearchCanvasDataError, read_fred_observations
from .fred_series import resolve_series

RATE_LAGS = {"month_over_month": 1, "year_over_year": 12}
SeriesId = Annotated[str, Field(pattern=r"^[A-Z0-9_-]{1,50}$")]
ComparisonRow = dict[str, str | int | float]
ObservationProvenance = dict[str, str | int]


class MonthlyComparisonRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    series_ids: Annotated[list[SeriesId], Field(min_length=1, max_length=3)]
    months: Annotated[int, Field(ge=2, le=60)] = 24
    aggregation: Literal["mean", "last"] = "mean"
    transform: Literal["levels", "index_100", "year_over_year", "month_over_month"] = (
        "levels"
    )


class ComparisonSource(TypedDict):
    id: str
    url: str


class MonthlyComparisonResult(TypedDict):
    status: Literal["ready", "no_data", "source_unavailable", "incompatible_series"]
    rows: list[ComparisonRow]
    sources: list[ComparisonSource]
    title: NotRequired[str]
    asOf: NotRequired[str | None]
    unit: NotRequired[str | None]
    fieldUnits: NotRequired[dict[str, str]]
    changes: NotRequired[list[ObservationProvenance]]
    comparisons: NotRequired[dict]
    seasonalAdjustment: NotRequired[dict[str, str]]
    scopeNote: NotRequired[str]
    reason: NotRequired[str]
    error: NotRequired[str]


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


def aligned_months(
    series, months, aggregation, transform, end
) -> tuple[list[ComparisonRow], list[ObservationProvenance]]:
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
    rendered: list[ComparisonRow] = []
    detail: list[ObservationProvenance] = []
    for month in eligible:
        label = _month_start(month).isoformat()[:7]
        row: ComparisonRow = {"date": label}
        dates: ObservationProvenance = {"date": label}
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


async def read_monthly_comparison(
    request: MonthlyComparisonRequest,
) -> MonthlyComparisonResult:
    codes = list(dict.fromkeys(request.series_ids))
    months, aggregation, transform = (
        request.months,
        request.aggregation,
        request.transform,
    )
    end = date.today()
    start = _month_start(
        _month(end.isoformat()) - months - RATE_LAGS.get(transform, 0) - 2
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
    sources: list[ComparisonSource] = [
        {"id": code, "url": f"{FRED_HOST}/series/{code}"} for code in source_codes
    ]
    adjustments = {}
    if len(codes) > 1 and transform in RATE_LAGS:
        metadata = await asyncio.gather(
            *(
                asyncio.to_thread(resolve_series, code)
                for code in codes
                if code != proxy
            )
        )
        adjustments = {
            code: item["seasonalAdjustment"]
            for code, item in zip((c for c in codes if c != proxy), metadata)
            if item.get("seasonalAdjustment")
        }
        if len(set(adjustments.values())) > 1:
            return {
                "status": "incompatible_series",
                "rows": [],
                "sources": sources,
                "seasonalAdjustment": adjustments,
                "reason": "Seasonal adjustment differs. Verify matching SA or NSA series and retry, or discuss the difference explicitly.",
            }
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
        units = dict.fromkeys(codes, "%" if transform in RATE_LAGS else "기준월=100")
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
    gap_note = ""
    if len(codes) == 2 and rows:
        left, right = codes
        if units[left] == units[right] and transform != "levels":
            widest = max(
                rows, key=lambda row: abs(float(row[left]) - float(row[right]))
            )
            gap = round(float(widest[left]) - float(widest[right]), 5)
            comparisons["largestAbsoluteGap"] = {
                **widest,
                "leftMinusRight": gap,
            }
            gap_note = f" 절댓값 최대 격차는 {widest['date']}, {left} − {right} = {gap:+,.3f}점."
        opposite_directions = []
        for previous, row in pairwise(rows):
            left_change = float(row[left]) - float(previous[left])
            right_change = float(row[right]) - float(previous[right])
            if (
                _month(str(row["date"])) - _month(str(previous["date"])) == 1
                and left_change * right_change < 0
            ):
                opposite_directions.append(
                    {
                        "date": row["date"],
                        "previousMonth": previous["date"],
                        left: round(left_change, 5),
                        right: round(right_change, 5),
                    }
                )
        comparisons["oppositeDirections"] = opposite_directions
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
    return {
        "status": "ready" if rows else "no_data",
        "comparisons": comparisons,
        "seasonalAdjustment": adjustments,
        "title": " · ".join(codes),
        "asOf": str(rows[-1]["date"]) if rows else None,
        "unit": unit,
        "fieldUnits": units,
        "rows": rows,
        "changes": details,
        "sources": sources,
        "scopeNote": summary + gap_note,
    }
