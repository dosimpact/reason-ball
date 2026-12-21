"""Align cross-source time series, normalize units, and compute Z-scores."""

from __future__ import annotations

import asyncio
import math
import re
from collections import defaultdict
from datetime import date, timedelta
from statistics import fmean
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .data import (
    FRED_CATALOG,
    FRED_HOST,
    FRED_UNITS,
    ResearchCanvasDataError,
    read_fred_observations,
)
from .fred_series import resolve_series

Provider = Literal["fred", "yahoo"]
Operation = Literal["level", "ratio", "percent_ratio", "spread"]
Frequency = Literal["quarterly", "monthly", "weekly"]
Aggregation = Literal["last", "mean"]
Standardization = Literal[
    "full_sample_zscore", "rolling_zscore", "detrended_zscore", "none"
]
SeriesId = Annotated[str, Field(pattern=r"^[A-Za-z0-9.^=_-]{1,50}$")]

_PERIODS_PER_YEAR: dict[Frequency, int] = {
    "quarterly": 4,
    "monthly": 12,
    "weekly": 52,
}
_DEFAULT_ROLLING_PERIODS: dict[Frequency, int] = {
    "quarterly": 20,
    "monthly": 36,
    "weekly": 52,
}
_Z_REFERENCE_LINES = [
    {"price": 2.0, "color": "chart-down", "title": "+2σ", "lineStyle": "dashed"},
    {"price": 1.0, "color": "chart4", "title": "+1σ", "lineStyle": "dotted"},
    {"price": 0.0, "color": "chart-neutral", "title": "0σ", "lineStyle": "dashed"},
    {"price": -1.0, "color": "chart2", "title": "-1σ", "lineStyle": "dotted"},
    {"price": -2.0, "color": "chart-up", "title": "-2σ", "lineStyle": "dashed"},
]


class DerivedSeriesRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    numerator_provider: Provider = "fred"
    numerator_id: SeriesId
    denominator_provider: Provider | None = None
    denominator_id: SeriesId | None = None
    operation: Operation = "percent_ratio"
    frequency: Frequency = "quarterly"
    aggregation: Aggregation = "last"
    lookback_years: Annotated[int, Field(ge=3, le=60)] = 25
    standardization: Standardization = "full_sample_zscore"
    rolling_periods: Annotated[int | None, Field(ge=4, le=120)] = None
    allow_index_proxy: bool = False

    @model_validator(mode="after")
    def validate_operands(self) -> Self:
        if self.operation == "level":
            if self.denominator_id is not None:
                raise ValueError("operation='level' does not accept denominator_id.")
            self.denominator_provider = None
        else:
            if not self.denominator_id:
                raise ValueError(f"operation='{self.operation}' requires denominator_id.")
            if self.denominator_provider is None:
                self.denominator_provider = "fred"
        self.numerator_id = self.numerator_id.upper()
        if self.denominator_id is not None:
            self.denominator_id = self.denominator_id.upper()
        return self


def _unit_dimension(unit: str | None) -> tuple[str, float] | None:
    if not unit:
        return None
    normalized = " ".join(unit.strip().lower().split())
    if normalized in {"millions of usd", "millions of u.s. dollars", "millions of dollars"}:
        return ("USD", 1e6)
    if normalized in {"billions of usd", "billions of u.s. dollars", "billions of dollars"}:
        return ("USD", 1e9)
    if normalized in {"usd", "dollars", "u.s. dollars"}:
        return ("USD", 1.0)
    if normalized == "millions of eur":
        return ("EUR", 1e6)
    if normalized == "billions of eur":
        return ("EUR", 1e9)
    if normalized == "hundreds of millions of jpy":
        return ("JPY", 1e8)
    if normalized in {"percent", "%", "percent per annum"}:
        return ("PERCENT", 1.0)
    if normalized in {"index", "index points", "지수 포인트"} or normalized.startswith("index "):
        return ("INDEX_POINTS", 1.0)
    if re.fullmatch(r"[a-z]{3}", normalized):
        return (normalized.upper(), 1.0)
    return None


def _current_bucket(day: date, frequency: Frequency) -> tuple[int, int]:
    if frequency == "quarterly":
        return (day.year, (day.month - 1) // 3 + 1)
    if frequency == "monthly":
        return (day.year, day.month)
    iso = day.isocalendar()
    return (iso.year, iso.week)


def _bucket_date_and_label(bucket: tuple[int, int], frequency: Frequency) -> tuple[str, str]:
    year, part = bucket
    if frequency == "quarterly":
        month = 3 * part - 2
        return date(year, month, 1).isoformat(), f"{year}-Q{part}"
    if frequency == "monthly":
        return date(year, part, 1).isoformat(), f"{year}-{part:02d}"
    monday = date.fromisocalendar(year, part, 1).isoformat()
    return monday, monday


def _bucket_series(
    rows: list[dict],
    frequency: Frequency,
    aggregation: Aggregation,
    today: date,
) -> dict[tuple[int, int], tuple[float, str]]:
    current = _current_bucket(today, frequency)
    groups: dict[tuple[int, int], list[tuple[str, float]]] = defaultdict(list)
    for row in rows:
        raw_date = row.get("date")
        value = row.get("value")
        if not isinstance(raw_date, str) or type(value) not in (int, float) or not math.isfinite(value):
            continue
        try:
            day = date.fromisoformat(raw_date)
        except ValueError:
            continue
        bucket = _current_bucket(day, frequency)
        if bucket >= current:
            continue
        groups[bucket].append((raw_date, float(value)))
    result: dict[tuple[int, int], tuple[float, str]] = {}
    for bucket, entries in groups.items():
        entries.sort(key=lambda item: item[0])
        aggregated = entries[-1][1] if aggregation == "last" else fmean(val for _, val in entries)
        result[bucket] = (aggregated, entries[-1][0])
    return result


def _pop_mean_stdev(values: list[float]) -> tuple[float, float]:
    mean_val = fmean(values)
    variance = sum((x - mean_val) ** 2 for x in values) / len(values)
    return mean_val, math.sqrt(variance)


def _standardize_rows(
    rows: list[dict],
    standardization: Standardization,
    frequency: Frequency,
    rolling_periods: int | None,
    lookback_periods: int,
) -> tuple[list[dict], dict]:
    if standardization == "none":
        trimmed = rows[-lookback_periods:]
        vals = [row["value"] for row in trimmed]
        stats: dict = {"count": len(vals), "standardization": "none", "ddof": 0}
        if vals:
            mu, sigma = _pop_mean_stdev(vals)
            low = min(trimmed, key=lambda r: r["value"])
            high = max(trimmed, key=lambda r: r["value"])
            stats.update(
                mean=round(mu, 4),
                stdev=round(sigma, 4),
                min=low["value"],
                minDate=low["date"],
                max=high["value"],
                maxDate=high["date"],
                latestValue=trimmed[-1]["value"],
                latestZScore=None,
            )
        return trimmed, stats

    if standardization == "rolling_zscore":
        window = rolling_periods or _DEFAULT_ROLLING_PERIODS[frequency]
        values = [row["value"] for row in rows]
        for idx, row in enumerate(rows):
            if idx + 1 < window:
                row["rollingMean"] = None
                row["zScore"] = None
                continue
            mu, sigma = _pop_mean_stdev(values[idx + 1 - window : idx + 1])
            row["rollingMean"] = round(mu, 4)
            row["rollingStdev"] = round(sigma, 4)
            row["zScore"] = round((row["value"] - mu) / sigma, 4) if sigma > 0 else None
        trimmed = rows[-lookback_periods:]
        vals = [row["value"] for row in trimmed]
        stats = {
            "latestWindowMean": trimmed[-1].get("rollingMean") if trimmed else None,
            "latestWindowStdev": trimmed[-1].get("rollingStdev") if trimmed else None,
            "count": len(vals),
            "standardization": standardization,
            "rollingPeriods": window,
            "ddof": 0,
        }
        if vals:
            mu, sigma = _pop_mean_stdev(vals)
            low = min(trimmed, key=lambda r: r["value"])
            high = max(trimmed, key=lambda r: r["value"])
            stats.update(
                mean=round(mu, 4),
                stdev=round(sigma, 4),
                min=low["value"],
                minDate=low["date"],
                max=high["value"],
                maxDate=high["date"],
                latestValue=trimmed[-1]["value"],
                latestZScore=trimmed[-1].get("zScore"),
            )
        return trimmed, stats

    trimmed = rows[-lookback_periods:]
    vals = [row["value"] for row in trimmed]
    stats = {"count": len(vals), "standardization": standardization, "ddof": 0}
    if not vals:
        return trimmed, stats

    mu, sigma = _pop_mean_stdev(vals)
    low = min(trimmed, key=lambda r: r["value"])
    high = max(trimmed, key=lambda r: r["value"])

    if standardization == "full_sample_zscore":
        for row in trimmed:
            row["mean"] = round(mu, 4)
            row["zScore"] = round((row["value"] - mu) / sigma, 4) if len(vals) >= 2 and sigma > 0 else None
        stats.update(mean=round(mu, 4), stdev=round(sigma, 4))
    else:
        n = len(vals)
        if n >= 3:
            t_mean = (n - 1) / 2.0
            s_tt = sum((t - t_mean) ** 2 for t in range(n))
            s_ty = sum((t - t_mean) * (vals[t] - mu) for t in range(n))
            slope = s_ty / s_tt if s_tt > 0 else 0.0
            intercept = mu - slope * t_mean
            fitted = [intercept + slope * t for t in range(n)]
            residuals = [vals[t] - fitted[t] for t in range(n)]
            _, residual_sigma = _pop_mean_stdev(residuals)
            for t, row in enumerate(trimmed):
                row["trend"] = round(fitted[t], 4)
                row["zScore"] = (
                    round(residuals[t] / residual_sigma, 4) if residual_sigma > 0 else None
                )
            stats.update(
                mean=round(mu, 4),
                stdev=round(sigma, 4),
                residualStdev=round(residual_sigma, 4),
                trendIntercept=round(intercept, 4),
                trendSlopePerPeriod=round(slope, 6),
            )
        else:
            for row in trimmed:
                row["trend"] = None
                row["zScore"] = None
            stats.update(mean=round(mu, 4), stdev=round(sigma, 4), residualStdev=None)

    stats.update(
        min=low["value"],
        minDate=low["date"],
        max=high["value"],
        maxDate=high["date"],
        latestValue=trimmed[-1]["value"],
        latestZScore=trimmed[-1].get("zScore"),
    )
    return trimmed, stats


def _load_yahoo_series(
    symbol: str,
    frequency: Frequency,
    lookback_years: int,
) -> tuple[list[dict], str, dict]:
    from graph.shared.tools.yahoo_finance import (
        PriceProviderError,
        fetch_historical_prices,
    )

    interval = "1wk" if frequency in {"quarterly", "monthly", "weekly"} and lookback_years > 5 else "1d"
    count = min(5000, lookback_years * (54 if interval == "1wk" else 260) + 52)
    try:
        cached = fetch_historical_prices(symbol, interval, count, False)
    except PriceProviderError as error:
        raise ResearchCanvasDataError(error.safe_message) from error
    rows = [
        {"date": price.trading_date.isoformat(), "value": float(price.close)}
        for price in cached.prices
        if not price.is_partial and math.isfinite(float(price.close))
    ]
    unit = "지수 포인트" if symbol.startswith("^") else (cached.prices[-1].currency if cached.prices else "USD")
    source = {
        "id": symbol,
        "title": f"Yahoo Finance {symbol} ({'주봉' if interval == '1wk' else '일봉'} 비조정 종가)",
        "url": f"https://finance.yahoo.com/quote/{symbol}/",
    }
    return rows, unit, source


async def _load_operand(
    provider: Provider,
    series_id: str,
    frequency: Frequency,
    start_date: date,
    fetch_years: int,
) -> tuple[list[dict], str | None, dict]:
    if provider == "fred":
        unit = FRED_UNITS.get(series_id)
        title = FRED_CATALOG.get(series_id, series_id).split("; ", 1)[0]
        if not unit:
            metadata = await asyncio.to_thread(resolve_series, series_id)
            unit = metadata.get("unit")
            title = metadata.get("title", title)
        source = {"id": series_id, "title": title, "url": f"{FRED_HOST}/series/{series_id}"}
        if not unit:
            return [], None, source
        rows = await asyncio.to_thread(read_fred_observations, series_id, start_date)
        return rows, unit, source
    return await asyncio.to_thread(_load_yahoo_series, series_id, frequency, fetch_years)


def _combine_unit_and_fn(
    request: DerivedSeriesRequest,
    num_unit: str,
    den_unit: str | None,
):
    if request.operation == "level":
        return num_unit, (lambda n, _d: n), False, None

    assert den_unit is not None and request.denominator_id is not None
    num_dim = _unit_dimension(num_unit)
    den_dim = _unit_dimension(den_unit)

    if num_dim and den_dim and num_dim[0] == den_dim[0]:
        scale = num_dim[1] / den_dim[1]
        if request.operation == "ratio":
            return "배", (lambda n, d: (n * scale) / d if d > 0 else None), False, None
        if request.operation == "percent_ratio":
            return "%", (lambda n, d: 100.0 * (n * scale) / d if d > 0 else None), False, None
        return den_unit, (lambda n, d: (n * scale) - d), False, None

    if (
        request.operation in {"ratio", "percent_ratio"}
        and num_dim
        and den_dim
        and num_dim[0] == "INDEX_POINTS"
        and den_dim[0] == "USD"
        and den_dim[1] == 1e9
    ):
        if not request.allow_index_proxy:
            return (
                None,
                None,
                True,
                (
                    f"{request.numerator_id}는 실제 시가총액 합계(USD)가 아닌 가격지수(지수 포인트)입니다. "
                    "FRED 공식 시가총액(BOGZ1LM883164105Q 또는 NCBEILQ027S)을 사용하거나, "
                    "지수 프록시 비율임을 명시하려면 allow_index_proxy=true로 호출하세요."
                ),
            )
        factor = 100.0 if request.operation == "percent_ratio" else 1.0
        proxy_unit = "지수 포인트/십억 USD 프록시"
        if factor == 100.0:
            proxy_unit += " × 100"
        return proxy_unit, (lambda n, d: factor * (n / d) if d > 0 else None), True, None

    return (
        None,
        None,
        False,
        f"서로 다른 단위({num_unit} vs {den_unit})는 직접 연산할 수 없습니다.",
    )


async def read_derived_series(request: DerivedSeriesRequest) -> dict:
    today = date.today()
    per_year = _PERIODS_PER_YEAR[request.frequency]
    lookback_periods = request.lookback_years * per_year
    extra_years = 0
    if request.standardization == "rolling_zscore":
        window = request.rolling_periods or _DEFAULT_ROLLING_PERIODS[request.frequency]
        extra_years = math.ceil(window / per_year) + 1
    fetch_years = request.lookback_years + extra_years
    start_date = today - timedelta(days=int(fetch_years * 366 + 120))

    sources: list[dict] = []
    try:
        num_rows, num_unit, num_source = await _load_operand(
            request.numerator_provider, request.numerator_id, request.frequency, start_date, fetch_years
        )
        sources.append(num_source)
        den_rows: list[dict] = []
        den_unit: str | None = None
        if request.denominator_id and request.denominator_provider:
            den_rows, den_unit, den_source = await _load_operand(
                request.denominator_provider, request.denominator_id, request.frequency, start_date, fetch_years
            )
            sources.append(den_source)
    except ResearchCanvasDataError as exc:
        return {"status": "source_unavailable", "error": str(exc), "sources": sources, "rows": []}

    if not num_unit or (request.denominator_id and not den_unit):
        return {
            "status": "source_unavailable",
            "error": "시계열 메타데이터(단위)를 확인할 수 없습니다.",
            "sources": sources,
            "rows": [],
        }

    output_unit, combine, is_proxy, incompatible_reason = _combine_unit_and_fn(request, num_unit, den_unit)
    if incompatible_reason:
        return {
            "status": "incompatible_series",
            "reason": incompatible_reason,
            "sources": sources,
            "rows": [],
        }

    assert output_unit is not None and combine is not None
    num_buckets = _bucket_series(num_rows, request.frequency, request.aggregation, today)
    if request.denominator_id:
        den_buckets = _bucket_series(den_rows, request.frequency, request.aggregation, today)
        common_buckets = sorted(set(num_buckets) & set(den_buckets))
    else:
        den_buckets = {}
        common_buckets = sorted(num_buckets)

    combined_rows: list[dict] = []
    for bucket in common_buckets:
        num_val, num_day = num_buckets[bucket]
        den_val, den_day = den_buckets[bucket] if den_buckets else (0.0, "")
        derived = combine(num_val, den_val)
        if derived is None or not math.isfinite(derived):
            continue
        iso_date, period_label = _bucket_date_and_label(bucket, request.frequency)
        entry: dict = {
            "date": iso_date,
            "period": period_label,
            "value": round(derived, 4),
            "numeratorValue": round(num_val, 4),
            "numeratorDate": num_day,
        }
        if den_buckets:
            entry["denominatorValue"] = round(den_val, 4)
            entry["denominatorDate"] = den_day
        combined_rows.append(entry)

    if not combined_rows:
        return {"status": "no_data", "sources": sources, "rows": [], "reason": "정렬된 공통 관측 기간이 없습니다."}

    rows, stats = _standardize_rows(
        combined_rows,
        request.standardization,
        request.frequency,
        request.rolling_periods,
        lookback_periods,
    )

    op_label = {
        "level": request.numerator_id,
        "ratio": f"{request.numerator_id} / {request.denominator_id}",
        "percent_ratio": f"{request.numerator_id} / {request.denominator_id} (%)",
        "spread": f"{request.numerator_id} − {request.denominator_id}",
    }[request.operation]
    if is_proxy:
        op_label = f"{request.numerator_id} / {request.denominator_id} ({output_unit})"
    std_labels = {
        "full_sample_zscore": "전체 표본 평균·모집단 표준편차(ddof=0) 기준 Z-score",
        "rolling_zscore": f"이동 {stats.get('rollingPeriods', '')}기간 평균·표준편차(ddof=0) 기준 Z-score",
        "detrended_zscore": "선형 추세선(OLS) 잔차·표준편차(ddof=0) 기준 추세제거 Z-score",
        "none": "표준화 없음(원 파생값)",
    }

    field_units: dict[str, str] = {
        "value": output_unit,
        "numeratorValue": num_unit,
    }
    if den_unit:
        field_units["denominatorValue"] = den_unit
    if request.standardization != "none":
        field_units["zScore"] = "σ"
    if request.standardization == "full_sample_zscore":
        field_units["mean"] = output_unit
    elif request.standardization == "rolling_zscore":
        field_units["rollingMean"] = output_unit
        field_units["rollingStdev"] = output_unit
    elif request.standardization == "detrended_zscore":
        field_units["trend"] = output_unit

    title = f"{op_label} · Z-score" if request.standardization != "none" else op_label
    latest = rows[-1]
    z_summary = (
        f", 최신 Z-score {latest['zScore']:+.2f}σ"
        if latest.get("zScore") is not None
        else ""
    )
    proxy_note = (
        " 주의: 분자는 실제 시가총액 합계가 아닌 가격지수(지수 포인트) 프록시입니다."
        if is_proxy
        else ""
    )
    method_note = f"표본 평균 {stats['mean']:,.2f}, 표준편차 {stats['stdev']:,.2f}"
    if request.standardization == "detrended_zscore" and stats.get("residualStdev") is not None:
        method_note = f"잔차 표준편차 {stats['residualStdev']:,.2f}"
    elif request.standardization == "rolling_zscore" and stats.get("latestWindowStdev") is not None:
        method_note = f"최신 창 평균 {stats['latestWindowMean']:,.2f}, 표준편차 {stats['latestWindowStdev']:,.2f}"
    scope_note = (
        f"{rows[0]['period']}~{latest['period']} 완료 {len(rows)}개 {request.frequency} 관측 · "
        f"{std_labels[request.standardization]}. "
        f"최신값 {latest['value']:,.2f} {output_unit}{z_summary} "
        f"({method_note})."
        f"{proxy_note}"
    )

    result = {
        "status": "ready",
        "title": title,
        "asOf": latest["date"],
        "firstDate": rows[0]["date"],
        "observationCount": len(rows),
        "unit": output_unit,
        "fieldUnits": field_units,
        "defaultPlotFields": ["zScore"] if request.standardization != "none" else ["value"],
        "isProxy": is_proxy,
        "stats": stats,
        "sources": sources,
        "methodology": (
            f"완료된 달력 {request.frequency} 버킷 기준 정렬({request.aggregation}). "
            f"연산: {op_label}. 단위 환산 후 {std_labels[request.standardization]} 산출.{proxy_note}"
        ),
        "scopeNote": scope_note,
        "rows": rows,
    }
    if request.standardization != "none":
        result["referenceLines"] = {"zScore": _Z_REFERENCE_LINES}
    return result
