"""Recompute the volume-at-price approximation from the raw provider response."""

import json
import math
import re
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from graph.agents.research_canvas_agent.nodes.openui.program import statements

_WINDOWS = {"1d": 126, "1wk": 52}
_CODE = "005930.KS"
_SOURCE = f"https://finance.yahoo.com/quote/{_CODE}/history/"
_PRICES = ("open", "high", "low", "close")
# Yahoo serializes price/adjustment factors at different float precisions by request range.
_PRICE_TOLERANCE_KRW = 0.05


def _price_reference(path, interval):
    data = json.loads(path.read_text())["chart"]["result"][0]
    meta = data["meta"]
    if meta["symbol"] != _CODE or meta["currency"] != "KRW" or meta["dataGranularity"] != interval:
        raise ValueError("Reference source has the wrong instrument, interval or currency")
    zone = ZoneInfo(meta["exchangeTimezoneName"])
    quotes = data["indicators"]["quote"][0]
    adjusted_closes = data["indicators"]["adjclose"][0]["adjclose"]
    observed = {}
    for i, stamp in enumerate(data["timestamp"]):
        trading_time = datetime.fromtimestamp(stamp, zone)
        # Yahoo may append a detached last-session quote after period-wide weekly OHLCV.
        if interval == "1wk" and trading_time.time() != datetime.min.time():
            continue
        raw = {key: quotes[key][i] for key in (*_PRICES, "volume")}
        adjusted = adjusted_closes[i]
        if not all(isinstance(value, int | float) and math.isfinite(value) for value in (*raw.values(), adjusted)):
            continue
        if raw["close"] <= 0 or adjusted <= 0:
            continue
        factor = adjusted / raw["close"]
        observed[trading_time.date().isoformat()] = {
            **{key: float(raw[key] * factor) for key in _PRICES},
            "volume": raw["volume"], "time": trading_time.date().isoformat(),
        }
    return [observed[day] for day in sorted(observed)]


def _levels(data):
    min_price = min(bar["low"] for bar in data)
    max_price = max(bar["high"] for bar in data)
    step = (max_price - min_price) / 24 or 1
    bins = defaultdict(list)
    for row in data:
        typical = math.fsum(row[k] for k in ("high", "low", "close")) / 3
        index = min(23, max(0, math.floor((typical - min_price) / step)))
        bins[index].append((typical, row["volume"]))
    computed = []
    for key, group in sorted(bins.items()):
        volume = sum(v for _, v in group)
        if volume:
            computed.append((math.fsum(price * v for price, v in group) / volume, volume, key))
    close = data[-1]["close"]
    by_volume = sorted(computed, key=lambda entry: (-entry[1], entry[2]))
    return [
        (label, price, volume)
        for label, direction in (("지지", -1), ("저항", 1))
        for price, volume, _ in [entry for entry in by_volume if direction * (entry[0] - close) > 0][:2]
    ]


def _amount(value):
    try:
        return float(str(value).replace(",", ""))
    except ValueError:
        return math.nan


def _near(value, expected, tolerance):
    return math.isclose(_amount(value), expected, rel_tol=0, abs_tol=tolerance)


def _display_levels(output, expected):
    table = output.get("rows", [])
    raw = output.get("levels", [])
    return len(table) == len(raw) == len(expected) and all(
        len(row) == 3 and row[0] == level.get("kind") == kind
        and _near(row[1], price, _PRICE_TOLERANCE_KRW + 0.00501) and _near(level.get("price"), price, _PRICE_TOLERANCE_KRW)
        and _near(row[2], volume, 0) and level.get("volume") == volume
        for row, level, (kind, price, volume) in zip(table, raw, expected, strict=True)
    )


def profile_checks(doc, answer, folder):
    """Grade archived bindings and separately captured daily/weekly UI-tool data."""
    parts = statements(doc.get("program") or "")
    selector = parts.get("levels", "")
    query = re.sub(r"\s+", "", parts.get("prices", ""))
    rows = []
    def check(axis, passed, evidence):
        rows.append({"axis": axis, "pass": bool(passed), "evidence": evidence, "kind": "reference"})

    check("fulfillment", (
        f'$ticker = "{_CODE}"' == parts.get("$ticker")
        and 'SegmentedControl($horizon,["6개월","1년","3년"])' in selector
        and 'Query("research_canvas_volume_profile",' in query and 'ticker:$ticker' in query
        and 'interval:$horizon=="6개월"?"1d":"1wk"' in query
        and 'count:$horizon=="6개월"?126:($horizon=="1년"?52:156)' in query
        and 'prices.rows' in parts.get("levelTable", "") and 'prices.chart' in parts.get("plot", "")
        and all(term in answer for term in ("일봉", "주봉"))
    ), "일봉 126개와 주봉 52/156개를 전환하고 표·차트가 같은 결과에 연결되는 선언")
    check("unit", "(주)" in parts.get("levelTable", "") and "prices.chart.currency" in parts.get("rangeNote", ""),
          "구간 거래량(주)과 거래 통화 바인딩")
    if folder is None:
        return rows

    folder = Path(folder)
    references = {}
    for interval in _WINDOWS:
        path = folder / f"samsung-volume-{interval}.raw.json"
        if path.is_file():
            references[interval] = _price_reference(path, interval)
    for interval, count in _WINDOWS.items():
        result = folder / f"samsung-profile-{interval}.json"
        if interval not in references or not result.is_file():
            continue
        independent = references[interval][-count:]
        output = json.loads(result.read_text())
        chart = output.get("chart", {})
        bars = chart.get("bars", [])
        if not independent:
            continue
        end = independent[-1]["time"]
        price_data = (
            len(bars) == count == len(independent)
            and all(
                rec.get("volume") == ref["volume"]
                and all(_near(rec.get(key), ref[key], _PRICE_TOLERANCE_KRW) for key in _PRICES)
                for rec, ref in zip(bars, independent, strict=True)
            )
        )
        if interval == "1wk" and references.get("1d") and bars:
            final_week = datetime.fromisoformat(end).date()
            daily_volume = sum(
                row["volume"] for row in references["1d"]
                if final_week <= datetime.fromisoformat(row["time"]).date() < final_week + timedelta(days=7)
            )
            check("number", daily_volume == independent[-1]["volume"] == bars[-1].get("volume"),
                  ["최종 완료주 일봉 거래량 합계", daily_volume, "원자료 주봉", independent[-1]["volume"],
                   "제품 주봉", bars[-1].get("volume")])
        check("period", (
            len(bars) == count == len(independent)
            and [b.get("time") for b in bars] == [b["time"] for b in independent]
            and end == chart.get("as_of") == output.get("asOf")
        ), [interval, independent[0]["time"], end, len(independent)])
        check("number", price_data and _near(output.get("close"), independent[-1]["close"], _PRICE_TOLERANCE_KRW),
              [interval, count, "독립 조정 OHLCV와 직전 종가", independent[-1]["close"]])
        expected = _levels(independent)
        check("number", _display_levels(output, expected), [interval, "24구간 독립 재계산", expected])
        indicators = chart.get("indicators", [])
        check("ux", len(indicators) == len(expected) and all(
            (series := entry.get("series", [])) and len(series) == 1
            and series[0].get("unit") == "KRW"
            and len(series[0].get("values", [])) == count
            and all(_near(v, price, _PRICE_TOLERANCE_KRW) for v in series[0]["values"])
            for entry, (_, price, _) in zip(indicators, expected, strict=True)
        ), [interval, "표와 함께 제공되는 가격대 차트 입력"])
        check("provenance", (
            chart.get("symbol") == _CODE and chart.get("currency") == "KRW"
            and chart.get("interval") == interval and chart.get("auto_adjust") is True
            and chart.get("source_url") == _SOURCE and "Yahoo Finance 조정 OHLCV" in parts.get("method", "")
        ), [interval, _SOURCE, "KRW, 배당 및 분할 조정"])
    return rows
