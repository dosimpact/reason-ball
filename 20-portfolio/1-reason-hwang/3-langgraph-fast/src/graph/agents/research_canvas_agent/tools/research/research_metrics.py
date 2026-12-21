"""Read-only calculations that supply dated evidence to the research agent."""

import asyncio
from collections.abc import Awaitable, Callable
from datetime import date, timedelta
from math import floor, isfinite
from typing import TYPE_CHECKING, Annotated, Literal

from langchain_core.tools import tool
from pydantic import Field

from domains.research_canvas import liquidity
from domains.research_canvas.data import (
    FRED_CATALOG,
    FRED_HOST,
    FRED_UNITS,
    ResearchCanvasDataError,
    read_fred_observations,
)
from domains.research_canvas.derived_series import (
    DerivedSeriesRequest,
    read_derived_series,
)
from domains.research_canvas.fred_series import resolve_series

from .macro_evidence import compare_market_strength, read_macro_measure

if TYPE_CHECKING:
    from ...schemas import ResearchCanvasQuery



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
async def read_series_window(
    series_id: SeriesId,
    days: Annotated[int, Field(ge=7, le=1827)] = 365,
    threshold: float | None = None,
) -> dict:
    """Read a full calendar window of original FRED observations, such as a year of daily yield spreads.
    When threshold is set, report continuous runs of observed values strictly below it.
    Gaps between observations are not interpolated. See scopeNote for extrema and limited coverage.
    """
    series = series_id.upper()
    source = _fred_source(series)
    unit = FRED_UNITS.get(series)
    if not unit:
        meta = await asyncio.to_thread(resolve_series, series)
        unit = meta.get("unit")
        source["title"] = meta.get("title", source["title"])
    metadata = {"title": source["title"], "unit": unit, "sources": [source],
                "methodology": "Original, published observations within the trailing calendar window; no interpolation."}
    if not unit:
        return _evidence(**metadata, error="FRED series metadata unavailable.")
    end = date.today()
    try:
        observed = await asyncio.to_thread(read_fred_observations, series, _safe_start(end, days + 370))
    except ResearchCanvasDataError as exc:
        return _evidence(**metadata, error=str(exc))
    if not observed:
        return _evidence(**metadata)
    last = date.fromisoformat(observed[-1]["date"])
    start = _safe_start(last, days).isoformat()
    rows = [row for row in observed if start < row["date"] <= last.isoformat()]
    runs = []
    if threshold is not None:
        active = None
        for row in rows:
            if row["value"] < threshold:
                if active is None:
                    active = {"시작 관측일": row["date"], "마지막 관측일": row["date"], "관측 수": 0}
                    runs.append(active)
                active["마지막 관측일"] = row["date"]
                active["관측 수"] += 1
            else:
                active = None
    result = _evidence(**metadata, rows=rows, changes=runs)
    if rows:
        low = min(rows, key=lambda r: r["value"])
        high = max(rows, key=lambda r: r["value"])
        result["scopeNote"] = (f"{rows[0]['date']} ~ {rows[-1]['date']} · {len(rows)}개 관측 · "
            f"최신 {rows[-1]['value']} {unit}, 최저 {low['value']} ({low['date']}), 최고 {high['value']} ({high['date']}).")
        if threshold is not None:
            result["scopeNote"] += f" {threshold:g} 미만 {len(runs)}개 구간(실제 관측일 기준)."
    return result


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
    # Keep the baseline week even when the most recent publication precedes the cutoff.
    start = _safe_start(end, (max(lookback_weeks, 13) + 2) * 7)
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
    if not levels:
        return _evidence(**metadata)
    last = levels[-1]
    latest = date.fromisoformat(last["date"])
    indexed = {row["date"]: row for row in levels}
    baseline = (latest - timedelta(weeks=lookback_weeks)).isoformat()
    selected_changes = [row for row in changes if row["date"] > baseline]
    # Give raw balance changes explicit names; TGA and RRP enter the proxy with the opposite sign.
    for row in selected_changes:
        row["Fed 자산 증감"] = row["Fed"]
        row["TGA 잔액 증감"] = -row["TGA"]
        row["RRP 잔액 증감"] = -row["RRP"]
    result = _evidence(**metadata, rows=[row for row in levels if str(row["date"]) >= baseline], changes=selected_changes)
    result["contributionFields"] = {"changes": {"components": ["Fed", "TGA", "RRP"], "total": "순유동성 변화"}}
    result["sourceDates"] = {code: max(values).isoformat() for code, values in zip(series, data, strict=True) if values}
    result["balanceExtremes"] = [
        {"항목": field, "구분": label, **select(selected_changes, key=lambda row: row[field])}
        for field in ("Fed 자산 증감", "TGA 잔액 증감", "RRP 잔액 증감")
        for label, select in (("최저 증감", min), ("최고 증감", max))
    ] if selected_changes else []
    result["horizons"] = []
    for end_lag, length, label in ((0, 4, "4주"), (0, 13, "13주"), (4, 4, "직전 4주")):
        stop = latest - timedelta(weeks=end_lag)
        start_date = stop - timedelta(weeks=length)
        before, after = indexed.get(start_date.isoformat()), indexed.get(stop.isoformat())
        if before and after:
            result["horizons"].append({
                "기간": label, "시작일": before["date"], "종료일": after["date"],
                "종료 순유동성": after["순유동성"],
                "Fed 기여": round(after["Fed"] - before["Fed"], 4),
                "TGA 기여": round(before["TGA"] - after["TGA"], 4),
                "RRP 기여": round(before["RRP"] - after["RRP"], 4),
                "순유동성 변화": round(after["순유동성"] - before["순유동성"], 4),
            })
    note = f"{last['date']} 순유동성 {last['순유동성']:,.3f}십억 달러. 총자산 − TGA − ON RRP."
    if selected_changes and selected_changes[-1]["date"] == last["date"]:
        change = selected_changes[-1]
        key = max(("Fed", "TGA", "RRP"), key=lambda component: abs(change[component]))
        note += f" 최신 주 절댓값 기준 최대 기여 항목은 {key}({change[key]:+,.3f}십억 달러)입니다."
        note += " 같은 주 기여 " + ", ".join(f"{item} {change[item]:+,.3f}" for item in ("Fed", "TGA", "RRP")) + f", 합계 {change['순유동성 변화']:+,.3f}십억 달러."
    note += " 원자료 최신 관측일 " + ", ".join(f"{key}={day}" for key, day in result["sourceDates"].items()) + "."
    result["scopeNote"] = note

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
    by_quarter = {_quarter_index(row["date"]): row for row in rows}
    display = []
    for row in rows[-lookback_quarters:]:
        prior = by_quarter.get(_quarter_index(row["date"]) - 1)
        display.append({**row, "전분기 증감": round(row["value"] - prior["value"], 3) if prior else None})
    result = _evidence(**metadata, rows=display, changes=_credit_changes(rows))
    if display:
        last = display[-1]
        consecutive = 0
        for row in reversed(display):
            change = row["전분기 증감"]
            if change is None or change <= 0:
                break
            consecutive += 1
        note = f"{last['date']} 미국 밖 비은행 차입자 달러 신용은 {last['value']:,.3f}십억 USD."
        if last["전분기 증감"] is not None:
            note += f" 전분기 대비 {last['전분기 증감']:+,.3f}십억 USD."
        if consecutive:
            note += f" 표시 기간에서 마지막 {consecutive}개 분기 연속 증가."
        result["scopeNote"] = note
    result["fieldUnits"] = {"value": "Billions of USD", "전분기 증감": "Billions of USD",
                            "absoluteChange": "Billions of USD", "percentChange": "%", "quartersBack": "분기"}
    return result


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
    from ...schemas import PriceQuery, Symbol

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
        close = bars[-1]["close"]
        levels = [{"date": observed, **row, "종가 대비 거리 (%)": round(100 * (row["price"] / close - 1), 3)
                   if close > 0 else None} for row in _volume_levels(bars)]
        return {
            **_evidence(**metadata, rows=levels),
            **context,
            "asOf": observed,
            "firstObservation": bars[0]["time"],
            "latestClose": close,
            "fieldUnits": {"price": snapshot.get("currency"), "volume": "주", "종가 대비 거리 (%)": "%"},
            "observationCount": len(bars),
        }

    return calculate_volume_profile


@tool(args_schema=DerivedSeriesRequest)
async def analyze_derived_series(**arguments) -> dict:
    """Align one or two FRED/Yahoo time series, normalize units, and compute ratios, spreads, or Z-scores.

    Use this whenever the question asks for a cross-series ratio/percentage (e.g., Buffett Indicator:
    Fed Z.1 US corporate equities BOGZ1LM883164105Q or NCBEILQ027S divided by nominal GDP with
    operation="percent_ratio", frequency="quarterly"), a spread, or any Z-score / rolling Z-score /
    linearly detrended Z-score chart. Returns aligned ISO dates, unit-normalized values, zScore (σ),
    reference lines (0, ±1σ, ±2σ), sample mean/stdev, and full provenance. For Yahoo index symbols
    such as ^W5000 divided by GDP, set allow_index_proxy=true and explicitly describe the result as
    an index-point proxy rather than exact aggregate USD market cap.
    """
    return await read_derived_series(DerivedSeriesRequest.model_validate(arguments))


RESEARCH_METRIC_TOOLS = (
    compare_market_strength,
    read_series_window,
    read_macro_measure,
    calculate_series_changes,
    calculate_usd_net_liquidity,
    read_offshore_usd_credit,
    analyze_derived_series,
)
