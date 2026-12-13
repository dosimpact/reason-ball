"""Yahoo Finance adapter and LangChain tool for daily price data."""

from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

import yfinance as yf
from langchain_core.tools import tool

from domains.technical_analysis.yahoo_quotes import read_week_check_quotes
from graph.shared.cache import InMemoryPriceCache, cached_price_data
from graph.shared.value_objects import PriceData


@dataclass(frozen=True, slots=True)
class PriceToolArtifact:
    prices: tuple[PriceData, ...]
    symbol: str
    currency: str | None
    exchange: str | None
    fetched_at: datetime | None
    cache_hit: bool
    cache_key: str | None
    error_code: str | None = None
    error_message: str | None = None


class PriceProviderError(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.safe_message = message


def _env_int(name: str, default: int, minimum: int = 1) -> int:
    try:
        value = int(os.getenv(name, str(default)))
    except ValueError:
        return default
    return max(minimum, value)


def _env_float(name: str, default: float, minimum: float = 0.1) -> float:
    try:
        value = float(os.getenv(name, str(default)))
    except ValueError:
        return default
    return max(minimum, value)


PRICE_CACHE_TTL_SECONDS = _env_float("PRICE_CACHE_TTL_SECONDS", 60.0)
PRICE_CACHE_MAXSIZE = _env_int("PRICE_CACHE_MAXSIZE", 128)
_price_cache = InMemoryPriceCache(maxsize=PRICE_CACHE_MAXSIZE)


def clear_price_cache() -> None:
    """Clear the process-local cache, primarily for deterministic tests."""

    _price_cache.clear()
    _origin_cache.clear()


def _decimal_or_none(value: object) -> Decimal | None:
    if value is None:
        return None
    try:
        numeric = float(str(value))
    except (TypeError, ValueError):
        return None
    if not math.isfinite(numeric):
        return None
    return Decimal(str(value))


def _metadata_datetime(value: object) -> datetime | None:
    if isinstance(value, datetime):
        return value
    if isinstance(value, (float, int)) and not isinstance(value, bool) and 0 <= value < 253402300800:
        return datetime.fromtimestamp(value, UTC)
    to_python = getattr(value, "to_pydatetime", None)
    if callable(to_python):
        result = to_python()
        return result if isinstance(result, datetime) else None
    return None


def _local_time(value: datetime, zone: ZoneInfo) -> datetime:
    return value.astimezone(zone) if value.tzinfo else value.replace(tzinfo=zone)


def _regular_close(metadata: dict[str, Any], zone: ZoneInfo) -> datetime | None:
    regular = metadata.get("currentTradingPeriod", {}).get("regular", {})
    end = _metadata_datetime(regular.get("end"))
    if end is None:
        return None
    close = _local_time(end, zone)
    # Yahoo sometimes reports the old KRX 15:00 cutoff even on ordinary 15:30 sessions.
    if zone.key == "Asia/Seoul" and metadata.get("exchangeName") in {"KSC", "KOE"}:
        return max(close, close.replace(hour=15, minute=30, second=0, microsecond=0))
    return close


def _is_partial_bar(
    trading_date: date,
    metadata: dict[str, Any],
    *,
    now: datetime | None = None,
) -> bool:
    zone = ZoneInfo(str(metadata.get("exchangeTimezoneName") or "UTC"))
    current = _local_time(now or datetime.now(zone), zone)
    if trading_date != current.date():
        return trading_date > current.date()
    close = _regular_close(metadata, zone)
    return close is None or close.date() != trading_date or current < close


def _is_partial_week(trading_date: date, metadata: dict[str, Any], *, now: datetime | None = None) -> bool:
    """Yahoo labels a weekly bar by its start, not its final trading session."""
    zone = ZoneInfo(str(metadata.get("exchangeTimezoneName") or "UTC"))
    current = _local_time(now or datetime.now(zone), zone)
    monday = trading_date - timedelta(days=trading_date.weekday())
    next_week = monday + timedelta(days=7)
    if current.date() >= next_week:
        return False
    if current.date() < monday:
        return True
    # Do not use stock-market weekends for crypto, futures or unknown calendars.
    if zone.key not in {"America/New_York", "Asia/Seoul"} or metadata.get("instrumentType") not in (
        None, "EQUITY", "ETF", "INDEX", "MUTUALFUND",
    ):
        return True
    friday = monday + timedelta(days=4)
    if current.date() > friday:
        return False
    close = _regular_close(metadata, zone)
    if close and close.date() == friday:
        return current < close
    # A holiday-shortened week can end before Friday. Only use a later
    # scheduled session when the previous trading timestamp confirms this week.
    if close and close.date() >= next_week:
        last_trade = _metadata_datetime(metadata.get("regularMarketTime"))
        if last_trade and monday <= _local_time(last_trade, zone).date() <= current.date():
            return False
    return True


def _history_period(count: int, interval: str = "1d") -> str:
    if interval == "1wk":
        return "max" if count > 500 else "10y"
    if count > 1250:
        return "max"
    if count > 500:
        return "10y"
    if count > 250:
        return "5y"
    if count > 120:
        return "2y"
    if count <= 20:
        return "1mo"
    if count <= 60:
        return "3mo"
    return "6mo"


def _provider_error(exc: Exception) -> PriceProviderError:
    name = type(exc).__name__.lower()
    message = str(exc).lower()
    if "ratelimit" in name or "rate limit" in message or "too many requests" in message:
        return PriceProviderError(
            "provider_rate_limited",
            "Yahoo Finance rate limit was reached. Please retry shortly.",
        )
    if "timeout" in name or "timed out" in message:
        return PriceProviderError(
            "provider_timeout",
            "Yahoo Finance did not respond in time. Please retry.",
        )
    return PriceProviderError(
        "provider_error",
        "Yahoo Finance price lookup failed. Please retry.",
    )


def _week_volume_without_duplicate(
    weekly, daily, stamp: datetime, week_start: date, reported_volume: int,
) -> int:
    anchor = datetime.combine(week_start, datetime.min.time(), stamp.tzinfo)
    week, detached = weekly.get(anchor), weekly.get(stamp)
    sessions = sorted(
        (t, quote) for t, quote in daily.items()
        if week_start <= t.date() < week_start + timedelta(days=7)
    )
    if not week or not detached or len(sessions) < 2 or sessions[-1][0].date() != stamp.date():
        return reported_volume
    if len({t.date() for t, _ in sessions}) != len(sessions):
        return reported_volume
    expected, extra = week["volume"], detached["volume"]
    if (
        type(expected) is not int or type(extra) is not int
        or expected <= 0 or extra <= 0 or reported_volume != expected + extra
    ):
        return reported_volume
    records = [row for _, row in sessions]
    if any(type(row["volume"]) is not int or row["volume"] < 0 for row in records):
        return reported_volume
    if any(row[k] is None for row in records for k in ("open", "high", "low", "close")):
        return reported_volume
    chart_values = (
        records[0]["open"], max(row["high"] for row in records),
        min(row["low"] for row in records), records[-1]["close"],
    )
    # yfinance occasionally adds a detached final session to a complete weekly
    # aggregate. Require the weekly OHLC and volume to match the daily rollup.
    if (
        chart_values == tuple(week[key] for key in ("open", "high", "low", "close"))
        and detached["close"] == week["close"]
        and sum(row["volume"] for row in records) == expected
    ):
        return expected
    return reported_volume


def _confirmed_weekly_volume(symbol, metadata, trading_date, reported_volume):
    last_trade = metadata.get("lastTrade") or {}
    timestamp = _metadata_datetime(last_trade.get("Time"))
    if timestamp is None:
        return reported_volume
    zone = ZoneInfo(str(metadata.get("exchangeTimezoneName") or "UTC"))
    stamp = _local_time(timestamp, zone)
    market_time = _metadata_datetime(metadata.get("regularMarketTime"))
    market_stamp = _local_time(market_time, zone) if market_time else None
    if market_stamp and market_stamp.date() == stamp.date():
        stamp = market_stamp  # yfinance normalizes lastTrade.Time to local midnight.
    if (
        stamp.date() <= trading_date or stamp.date() >= trading_date + timedelta(days=7)
        or metadata.get("instrumentType") not in {"EQUITY", "ETF"}
    ):
        return reported_volume
    source_data = read_week_check_quotes(symbol, zone)
    if source_data is None:
        return reported_volume
    weekly, daily = source_data
    return _week_volume_without_duplicate(weekly, daily, stamp, trading_date, reported_volume)


def _fetch_historical_prices_uncached(
    symbol: str,
    interval: str,
    count: int,
    auto_adjust: bool,
    *, fixed_origin: bool = False,
) -> tuple[PriceData, ...]:
    normalized_symbol = symbol.strip().upper()
    if normalized_symbol in {"", "UNKNOWN"}:
        raise PriceProviderError(
            "invalid_request",
            "A recognizable company name or ticker is required.",
        )
    if interval not in {"1d", "1wk"}:
        raise PriceProviderError("invalid_request", "Only daily and weekly price bars are supported.")
    if not 1 <= count <= 5000:
        raise PriceProviderError("invalid_request", "Price count must be between 1 and 5000.")

    try:
        ticker = yf.Ticker(normalized_symbol)
        frame = ticker.history(
            **({"start": "2000-01-01"} if fixed_origin else {"period": _history_period(count, interval)}),
            interval=interval,
            auto_adjust=auto_adjust,
            actions=False,
            repair=False,
            timeout=10,
        )
        metadata = dict(ticker.get_history_metadata() or {})
    except Exception as exc:
        raise _provider_error(exc) from exc

    if frame is None or frame.empty:
        raise PriceProviderError(
            "symbol_not_found",
            f"No Yahoo Finance daily prices were found for {normalized_symbol}.",
        )

    currency = str(metadata.get("currency") or "USD").upper()
    exchange = metadata.get("fullExchangeName") or metadata.get("exchangeName")
    exchange_name = str(exchange) if exchange else None
    index_timezone = getattr(frame.index, "tz", None)
    timezone_name = str(
        metadata.get("exchangeTimezoneName") or index_timezone or "UTC"
    )
    metadata["exchangeTimezoneName"] = timezone_name
    fetched_at = datetime.now(UTC)
    records: list[PriceData] = []
    rows = list(frame.sort_index().iterrows())
    if fixed_origin and len(rows) > 20000:
        raise PriceProviderError("history_limit", "Fixed-origin history exceeds 20000 bars")
    # A bounded request must not fail on unrelated older provider history.
    # Fixed-origin cumulative calculations intentionally validate their full history.
    if not fixed_origin:
        rows = rows[-count:]
    for position, (index, row) in enumerate(rows):
        open_price = _decimal_or_none(row.get("Open"))
        high_price = _decimal_or_none(row.get("High"))
        low_price = _decimal_or_none(row.get("Low"))
        close_price = _decimal_or_none(row.get("Close"))
        if (
            open_price is None
            or high_price is None
            or low_price is None
            or close_price is None
        ):
            continue
        adjusted_close = _decimal_or_none(row.get("Adj Close"))
        volume_value = row.get("Volume", 0)
        try:
            numeric_volume = float(str(volume_value))
            volume = int(numeric_volume) if math.isfinite(numeric_volume) else 0
        except (TypeError, ValueError):
            volume = 0
        index_datetime = _metadata_datetime(index)
        if index_datetime is None:
            continue
        trading_date = index_datetime.date()
        is_last = position == len(rows) - 1
        is_partial = is_last and (
            _is_partial_week(trading_date, metadata) if interval == "1wk"
            else _is_partial_bar(trading_date, metadata)
        )
        if is_last and not is_partial and interval == "1wk":
            volume = _confirmed_weekly_volume(normalized_symbol, metadata, trading_date, volume)
        try:
            record = PriceData(
                symbol=normalized_symbol,
                trading_date=trading_date,
                timezone=timezone_name,
                open=open_price,
                high=high_price,
                low=low_price,
                close=close_price,
                adjusted_close=adjusted_close,
                volume=volume,
                currency=currency,
                exchange=exchange_name,
                fetched_at=fetched_at,
                is_partial=is_partial,
            )
        except ValueError as exc:
            raise PriceProviderError(
                "invalid_provider_data",
                f"Yahoo Finance returned invalid {interval} price data.",
            ) from exc
        records.append(record)

    if not records:
        raise PriceProviderError(
            "empty_data",
            f"Yahoo Finance returned no usable daily prices for {normalized_symbol}.",
        )
    return tuple(records if fixed_origin else records[-count:])


fetch_historical_prices = cached_price_data(
    cache=_price_cache,
    ttl_seconds=PRICE_CACHE_TTL_SECONDS,
)(_fetch_historical_prices_uncached)


# Stable, declared calendar origin for cumulative TA. IPOs start at first available
# bar on/after this date; historical provider corrections remain identifiable.
def _fetch_origin_uncached(symbol, interval, count, auto_adjust):
    return _fetch_historical_prices_uncached(symbol, interval, count, auto_adjust, fixed_origin=True)

_origin_cache = InMemoryPriceCache(maxsize=16)
fetch_origin_prices = cached_price_data(
    cache=_origin_cache, ttl_seconds=PRICE_CACHE_TTL_SECONDS,
    provider="yahoo-finance-origin-2000-v1",
)(_fetch_origin_uncached)


def load_prices(ticker, interval, count, warmup, fetcher, *, auto_adjust=True):
    """Load complete price bars with indicator warmup and chart provenance."""
    if warmup >= 5000 and fetcher is fetch_historical_prices:
        cached = fetch_origin_prices(ticker, interval, 5000, auto_adjust)
    else:
        cached = fetcher(ticker, interval, min(5000, count + warmup + 1), auto_adjust)
    prices = [price for price in cached.prices if not price.is_partial]
    if not prices:
        raise PriceProviderError("empty_data", "완료된 가격 봉이 없습니다.")
    last = prices[-1]
    metadata = {
        "source": "Yahoo Finance",
        "symbol": last.symbol,
        "currency": last.currency,
        "exchange": last.exchange,
        "timezone": last.timezone,
        "auto_adjust": auto_adjust,
        "fetched_at": last.fetched_at.isoformat() if last.fetched_at else None,
        "cache_hit": cached.cache_hit,
        "interval": interval,
        "source_url": f"https://finance.yahoo.com/quote/{last.symbol}/history/",
    }
    return prices, metadata


def _artifact_content(artifact: PriceToolArtifact) -> str:
    payload = {
        "symbol": artifact.symbol,
        "currency": artifact.currency,
        "exchange": artifact.exchange,
        "fetched_at": (
            None if artifact.fetched_at is None else artifact.fetched_at.isoformat()
        ),
        "cache_hit": artifact.cache_hit,
        "cache_key": artifact.cache_key,
        "error_code": artifact.error_code,
        "error_message": artifact.error_message,
        "prices": [price.to_json_dict() for price in artifact.prices],
    }
    return json.dumps(payload, ensure_ascii=False)


def _get_historical_prices(
    symbol: str,
    interval: str = "1d",
    count: int = 10,
) -> tuple[str, PriceToolArtifact]:
    """Get the latest Yahoo Finance daily price bars for a company ticker."""

    normalized_symbol = symbol.strip().upper()
    try:
        cached = fetch_historical_prices(normalized_symbol, interval, count, False)
    except PriceProviderError as exc:
        artifact = PriceToolArtifact(
            prices=(), symbol=normalized_symbol, currency=None, exchange=None,
            fetched_at=None, cache_hit=False, cache_key=None,
            error_code=exc.code, error_message=exc.safe_message,
        )
        return _artifact_content(artifact), artifact
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        error = _provider_error(exc)
        artifact = PriceToolArtifact(
            prices=(), symbol=normalized_symbol, currency=None, exchange=None,
            fetched_at=None, cache_hit=False, cache_key=None,
            error_code=error.code, error_message=error.safe_message,
        )
        return _artifact_content(artifact), artifact

    first = cached.prices[0]
    artifact = PriceToolArtifact(
        prices=cached.prices,
        symbol=first.symbol,
        currency=first.currency,
        exchange=first.exchange,
        fetched_at=first.fetched_at,
        cache_hit=cached.cache_hit,
        cache_key=cached.cache_key,
    )
    return _artifact_content(artifact), artifact


get_historical_prices = tool(
    "get_historical_prices",
    response_format="content_and_artifact",
)(_get_historical_prices)
