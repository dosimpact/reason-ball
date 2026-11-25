"""Read-only calculations that supply dated evidence to the research agent."""

import asyncio
from collections.abc import Awaitable, Callable
from datetime import date, timedelta
from math import floor, isfinite
from typing import TYPE_CHECKING, Annotated, Literal

from langchain_core.tools import tool
from pydantic import Field

from domains.research_canvas import liquidity
from domains.research_canvas.fred_series import resolve_series
from domains.research_canvas.data import (
    FRED_CATALOG,
    FRED_HOST,
    FRED_UNITS,
    ResearchCanvasDataError,
    read_fred_observations,
)

from .macro_evidence import compare_market_strength, read_macro_measure

if TYPE_CHECKING:
    from .workflow import ResearchCanvasQuery



SeriesId = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,50}$")]
ComparisonDays = Annotated[int, Field(ge=1, le=730)]
LagDays = Annotated[int, Field(ge=0, le=45)]
LookbackWeeks = Annotated[int, Field(ge=2, le=104)]
LookbackQuarters = Annotated[int, Field(ge=2, le=20)]


def _fred_source(series: str) -> dict[str, str]:
    metadata = FRED_CATALOG.get(series, series)
    return {
        "id": series,
        "title": metadata.split("; ", 1)[0],
        "url": f"{FRED_HOST}/series/{series}",
    }


def _evidence(
    title: str,
    unit: str | None,
    sources: list[dict],
    *,
    rows: list[dict] | None = None,
    changes: list[dict] | None = None,
    methodology: str,
    error: str | None = None,
) -> dict:
    status = "source_unavailable" if error else "ready" if rows else "no_data"
    evidence = {
        "status": status,
        "title": title,
        "unit": unit,
        "sources": sources,
        "rows": rows or [],
        "changes": changes or [],
        "asOf": rows[-1]["date"] if rows else None,
        "methodology": methodology,
    }
    if error:
        evidence["error"] = error
    return evidence


def _cutoff(through: date | None) -> date:
    today = date.today()
    return min(through, today) if through else today


def _safe_start(end: date, days: int) -> date:
    return end - timedelta(days=min(days, (end - date.min).days))


def _observed_change(
    rows: list[dict], comparison_days: int, max_lag_days: int, year_over_year: bool
) -> list[dict]:
    if not rows:
        return []
    latest = rows[-1]
    observed = date.fromisoformat(latest["date"])
    if year_over_year:
        try:
            target = observed.replace(year=observed.year - 1)
        except ValueError:
            return []
        max_lag_days = 0
    else:
        target = _safe_start(observed, comparison_days)
    earliest = _safe_start(target, max_lag_days)
    baseline = next(
        (
            row
            for row in reversed(rows[:-1])
            if earliest.isoformat() <= row["date"] <= target.isoformat()
        ),
        None,
    )
    if baseline is None:
        return []
    delta = latest["value"] - baseline["value"]
    return [{
        "date": latest["date"],
        "baselineDate": baseline["date"],
        "baselineValue": baseline["value"],
        "value": latest["value"],
        "absoluteChange": delta,
        "percentChange": 100 * delta / baseline["value"] if baseline["value"] > 0 else None,
    }]


@tool
async def calculate_series_changes(
    series_id: SeriesId,
    comparison_days: ComparisonDays = 365,
    max_lag_days: LagDays = 7,
    through: date | None = None,
    year_over_year: bool = False,
) -> dict:
    """Compare the latest FRED observation with an earlier observation.

    Set comparison_days to the desired calendar-day horizon and max_lag_days
    to the allowed backward distance from the target date (0 for an exact
    match). Through bounds observation dates. Percent change requires a
    positive baseline. Absolute changes use the original series unit.
    Set year_over_year=true for the same calendar observation date in the
    previous year without a fallback. This overrides day and lag settings.
    """
    series = series_id.upper()
    source = _fred_source(series)
    verified = {} if series in FRED_CATALOG else await asyncio.to_thread(resolve_series, series)
    if verified:
        source["title"] = verified["title"]
    end = _cutoff(through)
    horizon = 366 if year_over_year else comparison_days + max_lag_days
    start = _safe_start(end, horizon + 370)
    baseline_rule = (
        "the observation on the same calendar date one year earlier."
        if year_over_year
        else "the last observation on or before the target within the requested tolerance."
    )
    metadata = {
        "title": source["title"],
        "unit": FRED_UNITS.get(series) or verified.get("unit"),
        "sources": [source],
        "methodology": (
            f"Latest observation on or before the cutoff, compared with {baseline_rule} "
            "Uses the currently published series, which may include revisions."
        ),
    }
    if not metadata["unit"]:
        return _evidence(**metadata, error="FRED series metadata unavailable.")
    try:
        observations = await asyncio.to_thread(read_fred_observations, series, start)
    except ResearchCanvasDataError as exc:
        return _evidence(**metadata, error=str(exc))
    rows = [row for row in observations if row["date"] <= end.isoformat()]
    changes = _observed_change(rows, comparison_days, max_lag_days, year_over_year)
    return _evidence(**metadata, rows=rows[-40:], changes=changes)


@tool
async def calculate_usd_net_liquidity(
    lookback_weeks: LookbackWeeks = 16,
    through: date | None = None,
) -> dict:
    """Calculate the Fed assets minus Treasury General Account minus ON RRP proxy.

    Returns aligned levels and signed contributions for consecutive weeks.
    Through bounds the observation dates. Each component and the proxy are
    reported in billions of USD.
    """
    end = _cutoff(through)
    start = _safe_start(end, lookback_weeks * 7)
    series = ("WALCL", "WDTGAL", "RRPONTSYD")
    metadata = {
        "title": "US net liquidity proxy",
        "unit": "Billions of USD",
        "sources": [_fred_source(code) for code in series],
        "methodology": (
            "Fed total assets − Treasury General Account − overnight reverse repo. "
            "Match weekly Fed and Treasury observation dates, using RRP on the "
            "same date or the prior calendar day. Contributions are signed "
            "component changes for observation pairs exactly seven days apart."
        ),
    }
    results = await asyncio.gather(
        *(asyncio.to_thread(liquidity._fred, code, start, end) for code in series),
        return_exceptions=True,
    )
    failure_messages = []
    data = []
    for code, result in zip(series, results, strict=True):
        if isinstance(result, ResearchCanvasDataError):
            failure_messages.append(f"{code}: {result}")
        elif isinstance(result, BaseException):
            raise result
        else:
            data.append(result)
    if failure_messages:
        return _evidence(**metadata, error="; ".join(failure_messages))
    levels, changes = liquidity.net_liquidity(*data)
    result = _evidence(**metadata, rows=levels, changes=changes)
    result["contributionFields"] = {"changes": {"components": ["Fed", "TGA", "RRP"], "total": "순유동성 변화"}}
    result["horizons"] = []
    if levels:
        latest = date.fromisoformat(levels[-1]["date"])
        for weeks in (4, 13):
            delta = liquidity.change(levels, "순유동성", weeks, max_lag=0)
            if delta is not None:
                result["horizons"].append({"기간": f"{weeks}주", "시작일": (latest - timedelta(weeks=weeks)).isoformat(),
                                           "종료일": latest.isoformat(), "순유동성 변화": round(delta, 4)})
    return result


def _quarter_end(period: str) -> date:
    year, quarter = map(int, period.split("-Q"))
    month = 3 * quarter
    day = 30 if month in (6, 9) else 31
    return date(year, month, day)


def _quarter_index(period: str) -> int:
    end = _quarter_end(period)
    return end.year * 4 + end.month // 3


def _credit_changes(rows: list[dict]) -> list[dict]:
    if not rows:
        return []
    latest = rows[-1]
    indexed = {_quarter_index(row["date"]): row for row in rows}
    latest_quarter = _quarter_index(latest["date"])
    changes = []
    for quarters_back in (1, 4):
        baseline = indexed.get(latest_quarter - quarters_back)
        if baseline is None:
            continue
        delta = latest["value"] - baseline["value"]
        changes.append({
            "date": latest["date"],
            "baselineDate": baseline["date"],
            "quartersBack": quarters_back,
            "absoluteChange": round(delta, 3),
            "percentChange": 100 * delta / baseline["value"] if baseline["value"] > 0 else None,
        })
    return changes


@tool
async def read_offshore_usd_credit(
    lookback_quarters: LookbackQuarters = 12,
    through: date | None = None,
) -> dict:
    """Read BIS USD credit outstanding to non-bank borrowers outside the United States.

    Returns quarter-end stocks (bank loans plus debt securities) in billions
    of USD and latest quarter-on-quarter and year-on-year changes when exact
    comparable periods exist. Through bounds quarter-end observation dates.
    """
    end = _cutoff(through)
    metadata = {
        "title": "BIS USD credit to non-bank borrowers outside the United States",
        "unit": "Billions of USD",
        "sources": [{"id": "BIS-GLI-E2.1", "title": "BIS Global Liquidity Indicators E2.1", "url": liquidity.BIS_URL}],
        "methodology": (
            "Quarter-end nominal credit outstanding. Changes use the value from "
            "the exact prior quarter or the same quarter in the prior year. "
            "Uses the currently published series, which may include revisions."
        ),
    }
    try:
        observations = await asyncio.to_thread(liquidity._bis, end)
    except (ResearchCanvasDataError, KeyError, ValueError) as exc:
        message = str(exc) if isinstance(exc, ResearchCanvasDataError) else "Invalid BIS response"
        return _evidence(**metadata, error=message)
    rows = [
        {"date": row["date"], "value": row["USD 신용 잔액"]}
        for row in observations
        if _quarter_end(row["date"]) <= end
    ]
    return _evidence(
        **metadata,
        rows=rows[-lookback_quarters:],
        changes=_credit_changes(rows),
    )


def _volume_levels(bars: list[dict]) -> list[dict]:
    # Match the 24-bin approximation used by the interactive volume profile.
    low = min(bar["low"] for bar in bars)
    high = max(bar["high"] for bar in bars)
    step = (high - low) / 24 or 1
    bins = [{"amount": 0.0, "volume": 0} for _ in range(24)]
    for bar in bars:
        typical = (bar["high"] + bar["low"] + bar["close"]) / 3
        bucket = bins[min(23, max(0, floor((typical - low) / step)))]
        bucket["amount"] += typical * bar["volume"]
        bucket["volume"] += bar["volume"]
    ranked = sorted(bins, key=lambda bucket: -bucket["volume"])
    candidates = [
        {"price": bucket["amount"] / bucket["volume"], "volume": bucket["volume"]}
        for bucket in ranked if bucket["volume"] > 0
    ]
    close = bars[-1]["close"]
    support = [row for row in candidates if row["price"] < close][:2]
    resistance = [row for row in candidates if row["price"] > close][:2]
    return [
        *({"kind": "support", **row} for row in support),
        *({"kind": "resistance", **row} for row in resistance),
    ]


def volume_profile_tool(read: Callable[["ResearchCanvasQuery"], Awaitable[dict]]):
    from .workflow import PriceQuery, Symbol

    @tool
    async def calculate_volume_profile(
        ticker: Symbol,
        interval: Literal["1d", "1wk"] = "1d",
        count: Annotated[int, Field(ge=2, le=200)] = 126,
    ) -> dict:
        """Find volume-weighted support and resistance around the latest completed close.

        Use 126 daily bars for roughly six months, or 52/156 weekly bars for
        roughly one/three years. Returns up to two levels per side with prices,
        provider-reported volume, sample coverage and the data source.
        """
        ticker = ticker.upper()
        snapshot = await read(PriceQuery(ticker=ticker, interval=interval, count=count))
        source = snapshot.get("source") or "OHLCV data provider"
        source_url = snapshot.get("source_url") or snapshot.get("sourceUrl")
        metadata = {
            "title": f"{ticker} volume-weighted support and resistance",
            "unit": snapshot.get("currency"),
            "sources": [{"id": f"{ticker}-OHLCV", "title": source, "url": source_url}] if source_url else [],
            "methodology": (
                "Assign each completed bar's volume to one of 24 equal-width price bins "
                "using its typical price (high + low + close) / 3. Rank bins separately "
                "above and below the latest close by total volume. The displayed price "
                "in each bin is the volume-weighted average typical price. "
                "This describes past volume concentration."
            ),
        }
        context = {"ticker": ticker, "interval": interval, "requestedCount": count}
        if not snapshot or snapshot.get("error") or snapshot.get("status") == "unavailable":
            return {
                **_evidence(**metadata, error="OHLCV data provider unavailable"),
                **context,
            }
        bars = [
            bar for bar in snapshot.get("bars", [])
            if bar.get("time") and all(
                isinstance(bar.get(key), (int, float)) and isfinite(bar[key])
                for key in ("high", "low", "close", "volume")
            )
        ]
        if not bars:
            return {**_evidence(**metadata), **context, "observationCount": 0}
        observed = bars[-1]["time"]
        levels = [{"date": observed, **row} for row in _volume_levels(bars)]
        return {
            **_evidence(**metadata, rows=levels),
            **context,
            "asOf": observed,
            "firstObservation": bars[0]["time"],
            "latestClose": bars[-1]["close"],
            "observationCount": len(bars),
        }

    return calculate_volume_profile


RESEARCH_METRIC_TOOLS = (
    compare_market_strength,
    read_macro_measure,
    calculate_series_changes,
    calculate_usd_net_liquidity,
    read_offshore_usd_credit,
)
