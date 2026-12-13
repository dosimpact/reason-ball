"""Read the unmerged Yahoo quotes used to verify a detached weekly session."""

from datetime import datetime
from urllib.parse import quote
from zoneinfo import ZoneInfo

import httpx


def _raw_yahoo_quotes(client, symbol: str, interval: str, zone: ZoneInfo):
    response = client.get(
        f"https://query1.finance.yahoo.com/v8/finance/chart/{quote(symbol, safe='')}",
        params={"interval": interval, "range": "1mo", "includePrePost": "false"},
    )
    response.raise_for_status()
    payload = response.json()["chart"]["result"][0]
    metadata = payload["meta"]
    if (
        metadata["symbol"] != symbol
        or metadata["dataGranularity"] != interval
        or metadata["exchangeTimezoneName"] != zone.key
    ):
        return {}
    quotes = payload["indicators"]["quote"][0]
    return {
        datetime.fromtimestamp(timestamp, zone): {
            key: quotes[key][index] for key in ("open", "high", "low", "close", "volume")
        }
        for index, timestamp in enumerate(payload["timestamp"])
    }


def read_week_check_quotes(symbol: str, zone: ZoneInfo):
    try:
        with httpx.Client(timeout=4, headers={"User-Agent": "Mozilla/5.0"}) as client:
            return (
                _raw_yahoo_quotes(client, symbol, "1wk", zone),
                _raw_yahoo_quotes(client, symbol, "1d", zone),
            )
    except (httpx.HTTPError, IndexError, KeyError, TypeError, ValueError):
        return None
