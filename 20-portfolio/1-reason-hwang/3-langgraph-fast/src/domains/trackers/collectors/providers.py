"""External provider adapters (FRED, XAUS, CFTC, Yahoo, WGC XLSX) for CLI use only."""
from __future__ import annotations

import io
import re
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import requests
from openpyxl import load_workbook
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

GOLD_HISTORY_URL = "https://xaus.com/api/v1/history"
GOLD_SPOT_URL = "https://xaus.com/api/v1/spot"
FRED_CSV_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"
FRED_API_URL = "https://api.stlouisfed.org/fred/series/observations"
CFTC_COT_URL = "https://publicreporting.cftc.gov/resource/72hh-3qpy.json"
YAHOO_CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"


def sanitize_error(exc: Exception, secrets: tuple[str, ...] = ()) -> str:
    """Strip API keys and query parameters from provider exception text."""
    text = str(exc)
    for secret in secrets:
        if secret:
            text = text.replace(secret, "[REDACTED]")
    text = re.sub(r"api_key=[^&\s'\"]+", "api_key=[REDACTED]", text, flags=re.IGNORECASE)
    return text[:240]


def _get(url: str, params: dict[str, str], source: str, secrets: tuple[str, ...] = ()) -> requests.Response:
    try:
        session = requests.Session()
        session.mount(
            "https://",
            HTTPAdapter(max_retries=Retry(total=3, backoff_factor=1, status_forcelist=[429, 500, 502, 503, 504])),
        )
        response = session.get(url, params=params, timeout=60, headers={"User-Agent": "reason-hwang-trackers/1.0"})
        response.raise_for_status()
        return response
    except requests.RequestException as exc:
        raise RuntimeError(f"{source} download failed: {sanitize_error(exc, secrets)}") from exc


def fetch_gold_history(start: date, end: date) -> pd.Series:
    response = _get(GOLD_HISTORY_URL, {}, "XAUS gold history")
    try:
        payload = response.json()
        if payload.get("symbol") != "XAUUSD" or payload.get("interval") != "daily":
            raise ValueError("unexpected symbol or interval")
        frame = pd.DataFrame(payload["points"])
        frame["date"] = pd.to_datetime(frame["d"], errors="raise")
        frame["gold_price"] = pd.to_numeric(frame["c"], errors="raise")
    except (ValueError, KeyError, TypeError) as exc:
        raise RuntimeError(f"XAUS gold history invalid response: {exc}") from exc
    frame = frame.loc[frame["date"].between(pd.Timestamp(start), pd.Timestamp(end)) & (frame["date"].dt.weekday < 5)]
    series = frame.drop_duplicates("date", keep="last").set_index("date")["gold_price"].sort_index()
    if series.empty or (series <= 0).any():
        raise RuntimeError("XAUS gold history has no valid weekday prices")
    return series


def fetch_gold_spot() -> dict[str, Any]:
    fetched_at = datetime.now(UTC).isoformat()
    try:
        response = requests.get(GOLD_SPOT_URL, params={"compact": "1"}, timeout=12)
        response.raise_for_status()
        raw = response.json()
        return {
            "price": float(raw["spot_usd_oz"]),
            "price_as_of": raw.get("price_as_of"),
            "updated_at": raw.get("updated_at"),
            "fetched_at": fetched_at,
            "status": raw.get("data_state", {}).get("status", "unknown"),
            "source": raw.get("price_source", "XAUS"),
        }
    except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
        return {"fetched_at": fetched_at, "status": "unavailable", "error": sanitize_error(exc)}


def fetch_fred(series_id: str, start: date, end: date, api_key: str | None = None) -> pd.Series:
    secrets = (api_key,) if api_key else ()
    if api_key:
        response = _get(
            FRED_API_URL,
            {
                "series_id": series_id,
                "api_key": api_key,
                "file_type": "json",
                "observation_start": start.isoformat(),
                "observation_end": end.isoformat(),
            },
            f"FRED {series_id}",
            secrets=secrets,
        )
        try:
            observations = response.json()["observations"]
            frame = pd.DataFrame(observations).rename(columns={"value": series_id, "date": "observation_date"})
        except (ValueError, KeyError, TypeError) as exc:
            raise RuntimeError(f"FRED {series_id} invalid API response") from exc
    else:
        response = _get(FRED_CSV_URL, {"id": series_id, "cosd": start.isoformat()}, f"FRED {series_id}")
        try:
            frame = pd.read_csv(io.StringIO(response.text))
        except Exception as exc:
            raise RuntimeError(f"FRED {series_id} invalid CSV") from exc
    try:
        dates = pd.to_datetime(frame["observation_date"], errors="raise")
        values = pd.to_numeric(frame[series_id].replace(".", pd.NA), errors="coerce")
        series = pd.Series(values.to_numpy(dtype=float), index=dates, name=series_id).sort_index().dropna()
    except (KeyError, ValueError, TypeError) as exc:
        raise RuntimeError(f"FRED {series_id} invalid observations") from exc
    series = series.loc[(series.index >= pd.Timestamp(start)) & (series.index <= pd.Timestamp(end))]
    if series.empty:
        raise RuntimeError(f"FRED {series_id} returned no observations")
    return series


def fetch_cftc_cot(start: date, end: date) -> pd.Series:
    params = {
        "$where": (
            "cftc_contract_market_code='088691' "
            f"AND report_date_as_yyyy_mm_dd >= '{start.isoformat()}' "
            f"AND report_date_as_yyyy_mm_dd <= '{end.isoformat()}'"
        ),
        "$order": "report_date_as_yyyy_mm_dd ASC",
        "$limit": "2000",
    }
    response = _get(CFTC_COT_URL, params, "CFTC COT 088691")
    try:
        rows = response.json()
        if not isinstance(rows, list) or not rows:
            raise ValueError("no rows")
        records = []
        for row in rows:
            dt = pd.to_datetime(str(row["report_date_as_yyyy_mm_dd"])[:10], errors="raise")
            records.append((dt, float(row["m_money_positions_long_all"]) - float(row["m_money_positions_short_all"])))
        frame = pd.DataFrame(records, columns=["date", "net"]).drop_duplicates("date", keep="last").set_index("date").sort_index()
        series = frame["net"].loc[(frame.index >= pd.Timestamp(start)) & (frame.index <= pd.Timestamp(end))]
    except (KeyError, ValueError, TypeError) as exc:
        raise RuntimeError(f"CFTC COT invalid observations: {exc}") from exc
    if series.empty:
        raise RuntimeError("CFTC COT returned no observations in range")
    return series


def fetch_yahoo_daily(symbol: str, years: int = 5) -> list[dict[str, Any]]:
    range_str = "5y" if years >= 5 else "3y" if years >= 3 else "1y"
    response = _get(
        YAHOO_CHART_URL.format(symbol=symbol),
        {"range": range_str, "interval": "1d"},
        f"Yahoo {symbol}",
    )
    payload = response.json()
    result = payload["chart"]["result"][0]
    timestamps = result["timestamp"]
    closes = result["indicators"]["quote"][0]["close"]
    points: dict[str, float] = {}
    for ts, close in zip(timestamps, closes):
        if close is None or not np.isfinite(close) or close <= 0:
            continue
        dt = datetime.fromtimestamp(ts, tz=UTC).date()
        if dt.weekday() < 5:
            points[dt.isoformat()] = float(close)
    return [{"time": k, "value": v} for k, v in sorted(points.items())]


def read_wgc_workbooks(directory: Path) -> pd.DataFrame:
    records: dict[str, dict[str, float]] = {}
    if not directory.is_dir():
        return pd.DataFrame(columns=["month", "etf_flow_usd_mn", "central_bank_net_tonnes"])
    etf_files = sorted(directory.glob("ETF_Flows_*.xlsx"))
    bank_files = sorted(directory.glob("Changes_latest_as_of_*_IFS.xlsx"))
    if etf_files:
        sheet = load_workbook(etf_files[-1], read_only=True, data_only=True)["Charts Data"]
        rows = sheet.values
        next(rows)
        header = next(rows)
        if tuple(header[:5]) != ("Date", "North America", "Europe", "Asia", "Other"):
            raise RuntimeError("WGC ETF Charts Data columns changed")
        for row in rows:
            if isinstance(row[0], datetime) and all(isinstance(v, (int, float)) for v in row[1:5]):
                records.setdefault(row[0].strftime("%Y-%m"), {})["etf_flow_usd_mn"] = sum(row[1:5]) / 1_000_000
    if bank_files:
        sheet = load_workbook(bank_files[-1], read_only=True, data_only=True)["Monthly"]
        rows = list(sheet.values)
        if rows[7][:3] != ("Country Lookup Column", "Country", "Comments"):
            raise RuntimeError("WGC central-bank Monthly columns changed")
        for col, observed in enumerate(rows[7]):
            if col < 3 or not isinstance(observed, datetime):
                continue
            values = [row[col] for row in rows[8:] if row[1] not in (None, "Turkey*") and isinstance(row[col], (int, float))]
            if values:
                records.setdefault(observed.strftime("%Y-%m"), {})["central_bank_net_tonnes"] = sum(values)
    frame = pd.DataFrame([{"month": month, **values} for month, values in sorted(records.items())])
    return frame if not frame.empty else pd.DataFrame(columns=["month", "etf_flow_usd_mn", "central_bank_net_tonnes"])
