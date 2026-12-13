from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd

from graph.shared.tools import yahoo_finance

FIXED_EXCHANGE_NOW = datetime(
    2026,
    8,
    28,
    12,
    tzinfo=ZoneInfo("America/New_York"),
)


class FakeTicker:
    history_calls = 0

    def __init__(self, symbol: str) -> None:
        self.symbol = symbol
        now = FIXED_EXCHANGE_NOW
        dates = pd.date_range(end=now.date(), periods=12, freq="B", tz=now.tzinfo)
        self.frame = pd.DataFrame(
            {
                "Open": [10.0 + index for index in range(12)],
                "High": [11.0 + index for index in range(12)],
                "Low": [9.0 + index for index in range(12)],
                "Close": [10.5 + index for index in range(12)],
                "Adj Close": [100.5 + index for index in range(12)],
                "Volume": [1000 + index for index in range(12)],
            },
            index=dates,
        )
        self.metadata = {
            "currency": "USD",
            "fullExchangeName": "NYSE",
            "exchangeTimezoneName": "America/New_York",
            "currentTradingPeriod": {
                "regular": {
                    "start": now - timedelta(hours=1),
                    "end": now + timedelta(hours=1),
                }
            },
        }

    def history(self, **kwargs):
        FakeTicker.history_calls += 1
        assert kwargs["interval"] == "1d"
        assert kwargs["auto_adjust"] is False
        return self.frame

    def get_history_metadata(self):
        return self.metadata


def test_yahoo_adapter_returns_latest_ten_close_bars(monkeypatch) -> None:
    monkeypatch.setattr(yahoo_finance.yf, "Ticker", FakeTicker)
    is_partial_bar = yahoo_finance._is_partial_bar
    monkeypatch.setattr(
        yahoo_finance,
        "_is_partial_bar",
        lambda trading_date, metadata: is_partial_bar(
            trading_date,
            metadata,
            now=FIXED_EXCHANGE_NOW,
        ),
    )

    prices = yahoo_finance._fetch_historical_prices_uncached("cpng", "1d", 10, False)

    assert len(prices) == 10
    assert prices == tuple(sorted(prices, key=lambda item: item.trading_date))
    assert prices[-1].symbol == "CPNG"
    assert prices[-1].close != prices[-1].adjusted_close
    assert prices[-1].is_partial is True


def test_tool_returns_typed_artifact_and_cache_hit(monkeypatch) -> None:
    FakeTicker.history_calls = 0
    monkeypatch.setattr(yahoo_finance.yf, "Ticker", FakeTicker)
    yahoo_finance.clear_price_cache()

    first_content, first_artifact = yahoo_finance._get_historical_prices(
        "CPNG", "1d", 10
    )
    second_content, second_artifact = yahoo_finance._get_historical_prices(
        "CPNG", "1d", 10
    )

    assert '"symbol": "CPNG"' in first_content
    assert len(first_artifact.prices) == 10
    assert first_artifact.cache_hit is False
    assert second_artifact.cache_hit is True
    assert second_content
    assert FakeTicker.history_calls == 1


def test_invalid_symbol_returns_structured_error() -> None:
    content, artifact = yahoo_finance._get_historical_prices("UNKNOWN", "1d", 10)

    assert artifact.error_code == "invalid_request"
    assert artifact.prices == ()
    assert "invalid_request" in content


def test_timeout_returns_structured_provider_error(monkeypatch) -> None:
    class TimeoutTicker:
        def __init__(self, symbol: str) -> None:
            self.symbol = symbol

        def history(self, **kwargs):
            raise TimeoutError("request timed out")

    monkeypatch.setattr(yahoo_finance.yf, "Ticker", TimeoutTicker)
    yahoo_finance.clear_price_cache()

    content, artifact = yahoo_finance._get_historical_prices("CPNG", "1d", 10)

    assert artifact.error_code == "provider_timeout"
    assert artifact.prices == ()
    assert "provider_timeout" in content


def test_rate_limit_returns_structured_provider_error(monkeypatch) -> None:
    class RateLimitedTicker:
        def __init__(self, symbol: str) -> None:
            self.symbol = symbol

        def history(self, **kwargs):
            raise RuntimeError("Too Many Requests")

    monkeypatch.setattr(yahoo_finance.yf, "Ticker", RateLimitedTicker)
    yahoo_finance.clear_price_cache()

    content, artifact = yahoo_finance._get_historical_prices("CPNG", "1d", 10)

    assert artifact.error_code == "provider_rate_limited"
    assert artifact.prices == ()
    assert "provider_rate_limited" in content


def test_invalid_provider_schema_returns_structured_error(monkeypatch) -> None:
    class InvalidSchemaTicker(FakeTicker):
        def __init__(self, symbol: str) -> None:
            super().__init__(symbol)
            self.frame.loc[self.frame.index[-1], "High"] = 1.0
            self.frame.loc[self.frame.index[-1], "Low"] = 2.0

    monkeypatch.setattr(yahoo_finance.yf, "Ticker", InvalidSchemaTicker)
    yahoo_finance.clear_price_cache()

    content, artifact = yahoo_finance._get_historical_prices("CPNG", "1d", 10)

    assert artifact.error_code == "invalid_provider_data"
    assert artifact.prices == ()
    assert "invalid_provider_data" in content


def test_bounded_history_ignores_invalid_rows_outside_requested_window(monkeypatch):
    class OldInvalidTicker(FakeTicker):
        def history(self, **kwargs):
            return self.frame

        def __init__(self, symbol):
            super().__init__(symbol)
            self.frame.iloc[0, self.frame.columns.get_loc("Close")] = -1

    monkeypatch.setattr(yahoo_finance.yf, "Ticker", OldInvalidTicker)
    prices = yahoo_finance._fetch_historical_prices_uncached(
        "000660.KS", "1wk", 10, True
    )
    assert len(prices) == 10
    assert all(price.close >= 0 for price in prices)


def test_invalid_row_inside_requested_window_still_fails(monkeypatch):
    import pytest

    class RecentInvalidTicker(FakeTicker):
        def history(self, **kwargs):
            return self.frame

        def __init__(self, symbol):
            super().__init__(symbol)
            self.frame.iloc[-1, self.frame.columns.get_loc("Close")] = -1

    monkeypatch.setattr(yahoo_finance.yf, "Ticker", RecentInvalidTicker)
    with pytest.raises(
        yahoo_finance.PriceProviderError, match="invalid 1wk price data"
    ):
        yahoo_finance._fetch_historical_prices_uncached("000660.KS", "1wk", 10, True)


def test_fixed_origin_still_validates_older_history(monkeypatch):
    import pytest

    class OldInvalidTicker(FakeTicker):
        def history(self, **kwargs):
            return self.frame

        def __init__(self, symbol):
            super().__init__(symbol)
            self.frame.iloc[0, self.frame.columns.get_loc("Close")] = -1

    monkeypatch.setattr(yahoo_finance.yf, "Ticker", OldInvalidTicker)
    with pytest.raises(yahoo_finance.PriceProviderError):
        yahoo_finance._fetch_historical_prices_uncached(
            "000660.KS", "1wk", 10, True, fixed_origin=True
        )


def test_last_completed_week_drops_only_confirmed_duplicate_volume(monkeypatch):
    zone = ZoneInfo("Asia/Seoul")
    monday = datetime(2024, 3, 4, tzinfo=zone)
    friday_trade = monday.replace(day=8, hour=15, minute=30)
    period = {"open": 10, "high": 13, "low": 9, "close": 12, "volume": 100}
    detached = {"open": 11, "high": 13, "low": 10, "close": 12, "volume": 35}
    intended = {
        "1wk": {monday: period, friday_trade: detached},
        "1d": {
            monday.replace(hour=9): {"open": 10, "high": 12, "low": 9, "close": 11, "volume": 65},
            friday_trade.replace(hour=9, minute=0): detached,
        },
    }

    def quotes(symbol, timezone):
        assert symbol == "ABC.KS"
        assert timezone == zone
        return intended["1wk"], intended["1d"]

    monkeypatch.setattr(yahoo_finance, "read_week_check_quotes", quotes)
    meta = {
        "exchangeTimezoneName": zone.key, "instrumentType": "EQUITY",
        "lastTrade": {"Time": friday_trade.replace(hour=0, minute=0)},
        "regularMarketTime": friday_trade,
    }
    assert yahoo_finance._confirmed_weekly_volume("ABC.KS", meta, monday.date(), 135) == 100
    # Broker feed mismatches, a difference that isn't the detached row, and missing
    # duplicate metadata cannot trigger the correction.
    assert yahoo_finance._confirmed_weekly_volume("ABC.KS", meta, monday.date(), 140) == 140
    intended["1d"][monday.replace(hour=9)]["volume"] = 61
    assert yahoo_finance._confirmed_weekly_volume("ABC.KS", meta, monday.date(), 135) == 135
    del meta["lastTrade"]
    assert yahoo_finance._confirmed_weekly_volume("ABC.KS", meta, monday.date(), 135) == 135
