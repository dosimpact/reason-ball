"""Compare a published monthly series with a benchmark and its preceding month."""

import asyncio
from datetime import date, timedelta
from math import isfinite
from typing import Annotated

from langchain_core.tools import tool
from pydantic import Field

from domains.research_canvas.data import ResearchCanvasDataError, read_fred_observations
from domains.research_canvas.fred_series import resolve_series

_Phases = {
    (1, 1): "확장",
    (1, -1): "둔화",
    (-1, 1): "회복",
    (-1, -1): "위축",
}


def _month(day: str) -> int:
    observed = date.fromisoformat(day)
    return observed.year * 12 + observed.month - 1


def monthly_phase_rows(observations: list[dict], benchmark: float) -> list[dict]:
    rows = []
    previous = None
    for row in sorted(observations, key=lambda item: item["date"]):
        observed = row["date"]
        level = row.get("value")
        if level is None or not isfinite(level):
            continue
        contiguous = previous is not None and _month(observed) - _month(previous["date"]) == 1
        change = level - previous["value"] if contiguous else None
        direction = (change > 0) - (change < 0) if change is not None else 0
        distance = level - benchmark
        side = (distance > 0) - (distance < 0)
        rows.append({
            "date": observed,
            "value": level,
            "benchmark": benchmark,
            "distance": round(distance, 8),
            "previousDate": previous["date"] if contiguous else None,
            "previousValue": previous["value"] if contiguous else None,
            "change": round(change, 8) if change is not None else None,
            "phase": _Phases.get((side, direction), "경계") if contiguous else "전월 자료 없음",
        })
        previous = row
    return rows


@tool
async def analyze_monthly_threshold(
    series_id: Annotated[str, Field(pattern=r"^[A-Z0-9_-]{1,50}$")],
    benchmark: float,
    observed_months: Annotated[int, Field(ge=2, le=60)] = 12,
    case_search_months: Annotated[int, Field(ge=2, le=120)] = 60,
) -> dict:
    """Read a monthly FRED series with a benchmark line, consecutive-month changes and phase examples.

    Returns the requested recent observed months in rows, the latest computation in latest,
    and the latest below/rising and above/falling examples in changes. Phase names are
    benchmark quadrants and should only be interpreted economically for a suitable index.
    """
    series = series_id.upper()
    source_url = f"https://fred.stlouisfed.org/series/{series}"
    metadata = await asyncio.to_thread(resolve_series, series)
    unit = metadata.get("unit")
    source = metadata.get("title") or series
    common = {"unit": unit, "source": source, "sourceUrl": source_url, "frequency": "Monthly"}
    if metadata.get("frequency", "").lower() != "monthly" or not isfinite(benchmark):
        return {**common, "status": "no_data", "rows": [], "reason": "월별 관측 지표 또는 기준값을 확인할 수 없습니다."}
    lookback = max(observed_months, case_search_months)
    try:
        observations = await asyncio.to_thread(
            read_fred_observations, series, date.today() - timedelta(days=(lookback + 2) * 32)
        )
    except ResearchCanvasDataError:
        return {**common, "status": "no_data", "rows": [], "reason": "공개 관측치를 조회할 수 없습니다."}
    rows = monthly_phase_rows(observations, benchmark)
    if not rows:
        return {**common, "status": "no_data", "rows": [], "reason": "유효한 월별 관측치가 없습니다."}
    latest = rows[-1]
    cutoff = _month(latest["date"]) - case_search_months + 1
    searched = [row for row in rows if _month(row["date"]) >= cutoff]
    examples = [
        example for phase in ("회복", "둔화")
        if (example := next((row for row in reversed(searched) if row["phase"] == phase), None))
    ]
    return {
        **common, "status": "ready", "asOf": latest["date"], "benchmark": benchmark,
        "rows": rows[-observed_months:], "latest": latest, "changes": examples,
        "searchStart": searched[0]["date"], "searchEnd": latest["date"],
        "scopeNote": (
            f"기준선 {benchmark:g} 대비 수준과 실제 직전 관측월 변화의 조합입니다. "
            f"사례 검색 범위 {searched[0]['date']} ~ {latest['date']}. "
            "전월이 결측이면 변화량을 계산하지 않습니다."
        ),
    }
