"""Annual KOSPI peak-to-trough drawdown from daily intraday highs and lows."""

from __future__ import annotations

import ast
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from .data import ResearchCanvasDataError, read_source

_START = date(1988, 1, 1)
_NAVER_DAILY = "https://api.finance.naver.com/siseJson.naver"
_SOURCE_URL = "https://stock.naver.com/domestic/index/KOSPI/price"
_SEOUL = ZoneInfo("Asia/Seoul")

EVENTS = (
    (
        "1997-11-21",
        "한국 정부의 IMF 지원 요청 발표",
        "https://www.elibrary.imf.org/view/journals/023/0026/001/article-A023-en.xml",
    ),
    (
        "2008-09-15",
        "리먼 브라더스 파산 신청",
        "https://www.federalreservehistory.org/essays/support-for-specific-institutions",
    ),
    (
        "2020-03-11",
        "WHO의 코로나19 팬데믹 평가 발표",
        "https://www.who.int/news-room/speeches/item/who-director-general-s-opening-remarks-at-the-media-briefing-on-covid-19---11-march-2020",
    ),
)


@dataclass(frozen=True)
class DailyRange:
    day: date
    high: Decimal
    low: Decimal


def parse_daily_ranges(payload: str, today: date) -> tuple[list[DailyRange], list[str]]:
    try:
        rows = ast.literal_eval(payload.strip())
        if not isinstance(rows, list) or len(rows) < 2:
            raise ValueError("missing OHLC rows")
        ranges: dict[date, DailyRange] = {}
        missing: set[date] = set()
        for record in rows[1:]:
            stamp, _, high, low, *_ = record
            session = datetime.strptime(stamp, "%Y%m%d").date()
            # Use only prior Seoul calendar dates; a same-day provider row may still change.
            if not _START <= session < today:
                continue
            upper, lower = (
                Decimal(str(value)).quantize(Decimal("0.01")) for value in (high, low)
            )
            if upper == lower == 0:
                missing.add(session)
                continue
            if not upper.is_finite() or not lower.is_finite() or not upper >= lower > 0:
                raise ValueError("invalid OHLC range")
            bar = DailyRange(session, upper, lower)
            if session in ranges and ranges[session] != bar:
                raise ValueError("conflicting OHLC rows")
            ranges[session] = bar
        if not ranges:
            raise ValueError("no eligible rows")
        return (
            sorted(ranges.values(), key=lambda row: row.day),
            [day.isoformat() for day in sorted(missing - ranges.keys())],
        )
    except (
        SyntaxError,
        TypeError,
        ValueError,
        ArithmeticError,
        RecursionError,
    ) as error:
        raise ResearchCanvasDataError(
            "코스피 일봉을 확인할 수 없습니다.", 502
        ) from error


def _annual_drawdown(bars: list[DailyRange], current_year: int) -> dict | None:
    peak_index = 0
    largest = Decimal(0)
    best = None
    for index, trough in enumerate(bars[1:], start=1):
        peak = bars[peak_index]
        decline = (peak.high - trough.low) / peak.high
        if decline > largest:
            largest = decline
            best = (peak_index, index)
        if trough.high > peak.high:
            peak_index = index
    if best is None:
        return None
    first, last = best
    peak, trough = bars[first], bars[last]
    start, end = peak.day.isoformat(), trough.day.isoformat()
    event = next((label for stamp, label, _ in EVENTS if start <= stamp <= end), None)
    return {
        "year": peak.day.year,
        "period": f"{peak.day.year} YTD"
        if peak.day.year == current_year
        else str(peak.day.year),
        "peakDate": start,
        "peakHigh": float(peak.high),
        "troughDate": end,
        "troughLow": float(trough.low),
        "days": (trough.day - peak.day).days,
        "sessions": last - first,
        "points": float(peak.high - trough.low),
        "drawdownPct": float(round(-100 * largest, 2)),
        "event": event or "해설 미검토",
    }


def read_kospi_mdd() -> dict:
    now = datetime.now(_SEOUL)
    raw = read_source(
        _NAVER_DAILY,
        params={
            "symbol": "KOSPI",
            "requestType": "1",
            "startTime": _START.strftime("%Y%m%d"),
            "endTime": now.strftime("%Y%m%d"),
            "timeframe": "day",
        },
        max_bytes=2 * 1024 * 1024,
    )
    bars, missing = parse_daily_ranges(raw, now.date())
    years = defaultdict(list)
    for bar in bars:
        years[bar.day.year].append(bar)
    rows = [
        row
        for group in years.values()
        if (row := _annual_drawdown(group, now.year)) is not None
    ]
    if not rows:
        raise ResearchCanvasDataError("최대낙폭을 계산할 일봉이 부족합니다.", 502)
    return {
        "status": "ready",
        "source": "Npay 증권 코스피 일봉",
        "sourceUrl": _SOURCE_URL,
        "firstDate": bars[0].day.isoformat(),
        "asOf": bars[-1].day.isoformat(),
        "fetchedAt": now.isoformat(timespec="seconds"),
        "observations": len(bars),
        "missingDates": missing,
        "unavailableYears": [
            year for year in range(_START.year, now.year + 1) if year not in years
        ],
        "rows": rows,
        "top": sorted(
            rows, key=lambda row: (row["troughLow"] / row["peakHigh"], row["year"])
        )[:10],
    }
