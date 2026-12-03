"""Observed macro data and date-aligned calculations for the liquidity dashboard."""

from __future__ import annotations

import asyncio
import csv
import io
import json
import math
import re
from bisect import bisect_right
from collections.abc import Awaitable
from datetime import date, timedelta
from itertools import pairwise
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile

import httpx

from .data import ResearchCanvasDataError, read_fred_observations, read_source

BOK_URL = (
    "https://www.bok.or.kr/eng/singl/baseRate/progress.do?dataSeCd=01&menuNo=400016"
)
BIS_URL = "https://data.bis.org/topics/GLI/BIS%2CWS_GLI%2C1.0/Q.USD.3P.N.A.I.B.USD"
BIS_CSV = "https://stats.bis.org/api/v1/data/BIS,WS_GLI,1.0/Q.USD.3P.N.A.I.B.USD"
ERP_URL = "https://pages.stern.nyu.edu/~adamodar/pc/implprem/ERPbymonth.xlsx"
NFCI_URL = "https://api.data.chicagofed.org/NFCI/nfci-data-series-csv.csv"
NFCI_DECOMPOSITION = "https://api.data.chicagofed.org/NFCI/nfci-decomposed-csv.csv"
FRED_SERIES = (
    "WALCL",
    "WDTGAL",
    "RRPONTSYD",
    "RRPONTSYAWARD",
    "SOFR",
    "IORB",
    "DTWEXBGS",
    "T10Y3M",
    "DFEDTARU",
    "DFEDTARL",
)

Series = dict[date, float]
Row = dict[str, str | float]
Rows = list[Row]


def observation_date(row: Row) -> str:
    return str(row["date"])


def observation_value(row: Row, key: str) -> float:
    return float(row[key])


def common_dates(*series: Series) -> list[date]:
    return sorted(set.intersection(*(set(values) for values in series)))


def net_liquidity(assets: Series, tga: Series, rrp: Series) -> tuple[Rows, Rows]:
    """Align Wednesday stocks. Use the prior day's RRP if Wednesday is unreported."""
    levels = []
    for day in common_dates(assets, tga):
        rrp_day = day if day in rrp else day - timedelta(days=1)
        if rrp_day not in rrp:
            continue
        fed, treasury, reverse_repo = assets[day] / 1000, tga[day] / 1000, rrp[rrp_day]
        levels.append(
            {
                "date": day.isoformat(),
                "Fed": fed,
                "TGA": treasury,
                "RRP": reverse_repo,
                "rrpDate": rrp_day.isoformat(),
                "순유동성": round(fed - treasury - reverse_repo, 4),
            }
        )
    contributions = []
    for before, after in pairwise(levels):
        if date.fromisoformat(after["date"]) - date.fromisoformat(
            before["date"]
        ) != timedelta(days=7):
            continue
        contributions.append(
            {
                "date": after["date"],
                "Fed": round(after["Fed"] - before["Fed"], 4),
                "TGA": round(before["TGA"] - after["TGA"], 4),
                "RRP": round(before["RRP"] - after["RRP"], 4),
                "순유동성 변화": round(after["순유동성"] - before["순유동성"], 4),
            }
        )
    return levels, contributions


def change(rows: Rows, key: str, weeks: int, *, max_lag: int = 3) -> float | None:
    if not rows:
        return None
    end = date.fromisoformat(observation_date(rows[-1]))
    target = end - timedelta(weeks=weeks)
    for row in reversed(rows):
        lag = (target - date.fromisoformat(observation_date(row))).days
        if 0 <= lag <= max_lag:
            return observation_value(rows[-1], key) - observation_value(row, key)
        if lag > max_lag:
            break
    return None


def ratio(numerator: Series, denominator: Series, label: str) -> Rows:
    return [
        {"date": day.isoformat(), label: round(numerator[day] / denominator[day], 6)}
        for day in common_dates(numerator, denominator)
        if numerator[day] > 0 and denominator[day] > 0
    ]


def align(series: dict[str, Series], *, scale: float = 1) -> Rows:
    return [
        {
            "date": day.isoformat(),
            **{
                label: round(values[day] * scale, 4) for label, values in series.items()
            },
        }
        for day in common_dates(*series.values())
    ]


def weekly(rows: Rows) -> Rows:
    by_week = {}
    for row in rows:
        week = date.fromisoformat(observation_date(row)).isocalendar()
        by_week[(week.year, week.week)] = row
    return list(by_week.values())


def policy_gap(upper: Series, lower: Series, bok: Series) -> Rows:
    bok_days = sorted(bok)
    rows = []
    for day in common_dates(upper, lower):
        index = bisect_right(bok_days, day) - 1
        if index >= 0:
            fed = (upper[day] + lower[day]) / 2
            korea = bok[bok_days[index]]
            rows.append(
                {
                    "date": day.isoformat(),
                    "Fed 목표금리 중간값": fed,
                    "한국은행 기준금리": korea,
                    "한미 금리차": round(100 * (fed - korea), 2),
                }
            )
    return rows


def _fred(code: str, start: date, through: date) -> Series:
    return {
        date.fromisoformat(observation_date(row)): row["value"]
        for row in read_fred_observations(code, start)
        if row["date"] <= through.isoformat()
    }


def _bok(through: date) -> Series:
    html = read_source(BOK_URL, max_bytes=4 * 1024 * 1024)
    match = re.search(r"var chartObj2_s\s*=\s*(\[\[.*?\]\])", html)
    if not match:
        raise ValueError("Bank of Korea base rate data missing")
    return {
        day: float(value)
        for raw_day, value in json.loads(match[1])
        if (day := date.fromisoformat(raw_day.strip().replace("/", "-"))) <= through
    }


def _nfci(through: date) -> Rows:
    raw = read_source(NFCI_DECOMPOSITION, max_bytes=1024 * 1024)
    rows = []
    for item in csv.DictReader(io.StringIO(raw)):
        observed = date.fromisoformat(item["Friday_of_Week"].replace("/", "-"))
        if not through - timedelta(weeks=56) <= observed <= through:
            continue
        values = {
            key: float(item[key]) for key in ("NFCI", "Risk", "Credit", "Leverage")
        }
        if all(map(math.isfinite, values.values())):
            rows.append(
                {
                    "date": observed.isoformat(),
                    **{key: round(value, 4) for key, value in values.items()},
                }
            )
    return sorted(rows, key=lambda row: row["date"])


def _bis(through: date) -> Rows:
    raw = read_source(
        BIS_CSV,
        params={"format": "csv", "startPeriod": f"{through.year - 5}-Q1"},
        max_bytes=256 * 1024,
    )
    return sorted(
        [
            {
                "date": row["TIME_PERIOD"],
                "USD 신용 잔액": round(float(row["OBS_VALUE"]) / 1000, 3),
            }
            for row in csv.DictReader(io.StringIO(raw))
            if row["UNIT_MULT"] == "6"
            and row["OBS_VALUE"]
            and re.fullmatch(r"\d{4}-Q[1-4]", row["TIME_PERIOD"])
            and date(int(row["TIME_PERIOD"][:4]), 3 * int(row["TIME_PERIOD"][-1]), 1)
            <= through
            and math.isfinite(float(row["OBS_VALUE"]))
        ],
        key=lambda row: row["date"],
    )


def _workbook_xml(archive: ZipFile, path: str) -> ElementTree.Element:
    if archive.getinfo(path).file_size > 2 * 1024 * 1024:
        raise ValueError("ERP worksheet exceeds the size limit")
    data = archive.read(path)
    if re.search(rb"<!DOCTYPE", data.replace(b"\x00", b"")):
        raise ValueError("Unexpected ERP worksheet document type")
    return ElementTree.fromstring(data)


def _erp(through: date) -> Rows:
    workbook = bytearray()
    with httpx.stream("GET", ERP_URL, timeout=12) as response:
        response.raise_for_status()
        for chunk in response.iter_bytes():
            if len(workbook) + len(chunk) > 2 * 1024 * 1024:
                raise ValueError("ERP workbook exceeds the size limit")
            workbook.extend(chunk)
    with ZipFile(io.BytesIO(workbook)) as archive:
        properties = _workbook_xml(archive, "xl/workbook.xml").find("{*}workbookPr")
        date_1904 = properties is not None and properties.get("date1904") in {
            "1",
            "true",
        }
        epoch = date(1904, 1, 1) if date_1904 else date(1899, 12, 30)
        sheet = _workbook_xml(archive, "xl/worksheets/sheet1.xml")
        strings = _workbook_xml(archive, "xl/sharedStrings.xml")
        labels = ["".join(node.itertext()) for node in strings]
    expected = {
        "A": "Start of month",
        "B": "S&P 500",
        "C": "T.Bond Rate",
        "J": "ERP (T12m)",
    }
    rows = []
    for row in sheet.findall("{*}sheetData/{*}row"):
        cells = {
            cell.get("r", "").rstrip("0123456789"): (
                cell.get("t"),
                cell.findtext("{*}v"),
            )
            for cell in row.findall("{*}c")
        }
        if row.get("r") == "1":
            if any(
                cells[key][0] != "s" or labels[int(cells[key][1] or "-1")] != name
                for key, name in expected.items()
            ):
                raise ValueError("Unexpected historical ERP columns")
            continue
        if any(
            key not in cells or cells[key][0] == "s" or cells[key][1] is None
            for key in expected
        ):
            continue
        month, sp500, treasury, erp = (
            float(cells[key][1] or "nan") for key in expected
        )
        if not all(map(math.isfinite, (month, sp500, treasury, erp))):
            continue
        observed = epoch + timedelta(days=int(month))
        if observed <= through:
            rows.append(
                {
                    "date": observed.isoformat(),
                    "S&P 500": sp500,
                    "미국채 10년": round(treasury * 100, 4),
                    "내재 ERP": round(erp * 100, 4),
                    "주식 기대수익률": round((treasury + erp) * 100, 4),
                }
            )
    return sorted(rows, key=lambda row: row["date"])


def _etf(ticker: str, through: date, count: int = 110) -> Series:
    from graph.subgraph.price_agent.tools.yahoo_finance import (
        PriceProviderError,
        fetch_historical_prices,
    )

    try:
        prices = fetch_historical_prices(ticker, "1d", count, False).prices
    except PriceProviderError as error:
        raise ResearchCanvasDataError(error.safe_message) from error
    return {
        price.trading_date: float(price.close)
        for price in prices
        if price.currency == "USD"
        and not price.is_partial
        and price.trading_date <= through
    }


async def load_liquidity_sources(through: date) -> dict:
    tasks: dict[str, Awaitable[Series | Rows]] = {
        code: asyncio.to_thread(
            _fred,
            code,
            through - timedelta(weeks=16),
            through,
        )
        for code in FRED_SERIES
    }
    tasks.update(
        {
            ticker: asyncio.to_thread(_etf, ticker, through)
            for ticker in ("EEM", "VEA", "RSP", "SPY")
        }
    )
    tasks.update(
        {
            "bok": asyncio.to_thread(_bok, through),
            "bis": asyncio.to_thread(_bis, through),
            "erp": asyncio.to_thread(_erp, through),
            "nfci": asyncio.to_thread(_nfci, through),
        }
    )
    results = await asyncio.gather(*tasks.values(), return_exceptions=True)
    sources = {}
    for name, result in zip(tasks, results, strict=True):
        if isinstance(
            result,
            (
                ResearchCanvasDataError,
                httpx.HTTPError,
                ValueError,
                KeyError,
                IndexError,
                BadZipFile,
                ElementTree.ParseError,
            ),
        ):
            continue
        if isinstance(result, BaseException):
            raise result
        sources[name] = result
    return sources
