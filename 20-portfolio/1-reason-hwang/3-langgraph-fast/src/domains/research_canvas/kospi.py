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
        "1997-12-04",
        "IMF 이사회 한국 대기성 차관 승인",
        "https://www.imf.org/en/news/articles/2015/09/28/04/53/pn99115",
    ),
    (
        "1998-03-31",
        "한국 은행 외채 구조조정 합의 서명",
        "https://www.elibrary.imf.org/display/book/9781557757838/ch04.xml",
    ),
    (
        "2000-07-12",
        "한국 정부의 대우 등 기업 구조조정 계획 제출",
        "https://www.imf.org/external/np/loi/2000/kor/01/index.htm",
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
    close: Decimal | None = None


def parse_daily_ranges(payload: str, today: date) -> tuple[list[DailyRange], list[str]]:
    try:
        rows = ast.literal_eval(payload.strip())
        if not isinstance(rows, list) or len(rows) < 2:
            raise ValueError("missing OHLC rows")
        ranges: dict[date, DailyRange] = {}
        missing: set[date] = set()
        for record in rows[1:]:
            stamp, _, high, low, close, *_ = record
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
            closing = Decimal(str(close)).quantize(Decimal("0.01")) if close is not None else None
            if closing is not None and (not closing.is_finite() or closing <= 0):
                closing = None
            bar = DailyRange(session, upper, lower, closing)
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
    if len(bars) < 2:
        return None
    year = bars[0].day.year
    peak = trough = None
    start = end = None
    days = sessions = 0
    event = None
    if best:
        first, last = best
        peak, trough = bars[first], bars[last]
        start, end = peak.day.isoformat(), trough.day.isoformat()
        days = (trough.day - peak.day).days
        sessions = last - first
        event = next(
            ((stamp, label, url) for stamp, label, url in EVENTS if start <= stamp <= end),
            None,
        )
    first_close, last_close = bars[0].close, bars[-1].close
    annual_return = (
        float(round(100 * (last_close / first_close - 1), 2))
        if first_close is not None and last_close is not None
        else None
    )
    return {
        "year": year,
        "period": f"{year} YTD" if year == current_year else str(year),
        "peakDate": start,
        "peakHigh": float(peak.high) if peak else None,
        "troughDate": end,
        "troughLow": float(trough.low) if trough else None,
        "days": days,
        "sessions": sessions,
        "points": float(peak.high - trough.low) if peak and trough else 0.0,
        "drawdownPct": float(round(-100 * largest, 2)),
        "firstDate": bars[0].day.isoformat(),
        "lastDate": bars[-1].day.isoformat(),
        "firstClose": float(first_close) if first_close is not None else None,
        "lastClose": float(last_close) if last_close is not None else None,
        "annualReturnPct": annual_return,
        "observations": len(bars),
        "event": event[1] if event else "확인된 사건 없음",
        "eventDate": event[0] if event else None,
        "eventUrl": event[2] if event else None,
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
    top = sorted(
        rows,
        key=lambda row: (row["troughLow"] / row["peakHigh"] if row["peakHigh"] else 1, row["year"]),
    )[:10]
    gaps = [year for year in range(_START.year, now.year + 1) if year not in years]
    insufficient = sorted(years.keys() - {row["year"] for row in rows})
    by_year = {row["year"]: row["drawdownPct"] for row in rows}
    heatmap = [
        {
            "label": f"{decade}년대",
            "values": [by_year.get(year) for year in range(decade, decade + 10)],
        }
        for decade in range(_START.year // 10 * 10, now.year // 10 * 10 + 1, 10)
    ]
    return {
        "status": "ready",
        "source": "Npay 증권 코스피 일봉",
        "sourceUrl": _SOURCE_URL,
        "firstDate": bars[0].day.isoformat(),
        "asOf": bars[-1].day.isoformat(),
        "fetchedAt": now.isoformat(timespec="seconds"),
        "observations": len(bars),
        "missingDates": missing,
        "unavailableYears": gaps,
        "insufficientYears": insufficient,
        "firstRequestedDate": _START.isoformat(),
        "heatmap": heatmap,
        "rows": rows,
        "top": top,
        "deepest": top[0],
        "longest": max(rows, key=lambda row: row["sessions"]),
        "longestCalendar": max(rows, key=lambda row: row["days"]),
    }
