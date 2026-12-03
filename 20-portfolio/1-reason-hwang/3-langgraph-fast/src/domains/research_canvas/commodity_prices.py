"""Published EIA observations and completed Yahoo Finance commodity closes."""

import math
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from urllib.parse import quote

from lxml import html

from graph.subgraph.price_agent.tools.yahoo_finance import (
    PriceProviderError,
    fetch_historical_prices,
)

from .data import ResearchCanvasDataError, read_source

WTI = "PET.RWTC.D"
EIA_URL = "https://www.eia.gov/dnav/pet/hist/rwtcD.htm"
_WEEK_START = re.compile(r"^(\d{4}\s+[A-Za-z]{3}-\s*\d{1,2})\s+to\s+")


@dataclass(frozen=True)
class Commodity:
    label: str
    unit: str
    provider: str
    url: str
    decimals: int


def _future(ticker: str, label: str, unit: str, decimals: int) -> Commodity:
    return Commodity(
        label,
        unit,
        "Yahoo Finance · 연속 선물",
        f"https://finance.yahoo.com/quote/{quote(ticker, safe='')}/history/",
        decimals,
    )


COMMODITIES = {
    WTI: Commodity("Cushing WTI 현물", "USD/배럴", "EIA", EIA_URL, 2),
    "GC=F": _future("GC=F", "COMEX 금 선물", "USD/트로이온스", 1),
    "SI=F": _future("SI=F", "COMEX 은 선물", "USD/트로이온스", 3),
    "HG=F": _future("HG=F", "COMEX 구리 선물", "USD/파운드", 4),
}


def parse_eia_daily_table(source: str) -> dict[date, float]:
    """Use each Monday's full date and retain the weekday position of missing cells."""
    if not source.strip():
        return {}
    values = {}
    for row in html.fromstring(source).xpath("//tr[td[@class='B6']]"):
        cells = row.xpath("./td")
        if len(cells) != 6:
            continue
        week = _WEEK_START.match(cells[0].text_content().strip())
        if not week:
            continue
        try:
            monday = datetime.strptime(week[1].replace("- ", "-"), "%Y %b-%d").date()
        except ValueError:
            continue
        for offset, cell in enumerate(cells[1:]):
            try:
                value = float(cell.text_content().strip())
            except ValueError:
                continue
            if math.isfinite(value):
                values[monday + timedelta(days=offset)] = value
    return values


def _read_series(code: str, count: int) -> dict[date, float]:
    if code == WTI:
        return parse_eia_daily_table(read_source(EIA_URL, max_bytes=2 * 1024 * 1024))
    try:
        prices = fetch_historical_prices(code, "1d", max(60, count * 2), False).prices
    except PriceProviderError as error:
        raise ResearchCanvasDataError(error.safe_message) from error
    return {
        price.trading_date: float(price.close)
        for price in prices
        if not price.is_partial and price.currency == "USD"
    }


def read_commodity_prices(series: str, count: int, indexed: bool) -> dict:
    codes = series.split(",")
    if len(set(codes)) != len(codes) or any(code not in COMMODITIES for code in codes):
        raise ResearchCanvasDataError(
            "지원하는 원자재 코드를 중복 없이 지정하세요.", 422
        )
    instruments = [COMMODITIES[code] for code in codes]
    if not indexed and len({item.unit for item in instruments}) != 1:
        raise ResearchCanvasDataError(
            "단위가 다른 시계열은 첫날 100 기준으로 비교하세요.", 422
        )
    with ThreadPoolExecutor(max_workers=len(codes)) as executor:
        observations = list(executor.map(lambda code: _read_series(code, count), codes))
    common_dates = sorted(set.intersection(*(set(values) for values in observations)))
    if len(common_dates) < count:
        raise ResearchCanvasDataError(f"공통 관측치가 {count}개보다 적습니다.", 404)
    dates = common_dates[-count:]
    first, last = dates[0], dates[-1]
    baselines = [values[first] for values in observations]
    if indexed and 0 in baselines:
        raise ResearchCanvasDataError(
            "첫날 가격이 0인 시계열은 지수화할 수 없습니다.", 422
        )

    colors = ("#0f766e", "#a16207", "#6352a1", "#a03355")
    raw_rows = [
        [day.isoformat(), *(values[day] for values in observations)] for day in dates
    ]
    charts = [
        {
            "id": code,
            "type": "line",
            "title": item.label,
            "color": color,
            "data": [
                {
                    "time": day.isoformat(),
                    "value": values[day] / baseline * 100 if indexed else values[day],
                }
                for day in dates
            ],
        }
        for code, item, color, values, baseline in zip(
            codes, instruments, colors, observations, baselines
        )
    ]
    summary = [
        [
            item.label,
            item.unit,
            first.isoformat(),
            baseline,
            last.isoformat(),
            values[last],
            round((values[last] / baseline - 1) * 100, 2) if baseline else "—",
        ]
        for item, values, baseline in zip(instruments, observations, baselines)
    ]
    # Table formats numeric cells to two decimals, so preserve quoted precision
    # in display cells while retaining numeric values for calculations and evidence.
    display_summary = [
        [
            *row[:3],
            f"{row[3]:,.{item.decimals}f}",
            row[4],
            f"{row[5]:,.{item.decimals}f}",
            row[6],
        ]
        for row, item in zip(summary, instruments)
    ]
    display_rows = [
        [
            day,
            *(
                f"{value:,.{item.decimals}f}"
                for value, item in zip(values, instruments)
            ),
        ]
        for day, *values in raw_rows
    ]
    sources = [f"[{item.label} · {item.provider}]({item.url})" for item in instruments]
    return {
        "asOf": last.isoformat(),
        "rows": raw_rows,
        "displayRows": display_rows,
        "columns": ["날짜", *(f"{item.label} ({item.unit})" for item in instruments)],
        "summary": summary,
        "displaySummary": display_summary,
        "source": " · ".join(dict.fromkeys(item.provider for item in instruments)),
        "sourceUrl": instruments[0].url,
        "sourceLinks": "\n\n".join(sources),
        "chart": {
            "title": "첫날 = 100" if indexed else instruments[0].unit,
            "series": charts,
        },
    }
