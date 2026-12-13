"""Compare the official OECD CLI release with the FRED redistribution."""

import asyncio
import csv
import io
import math
import re
from datetime import UTC, date, datetime

from bs4 import BeautifulSoup

from .data import FRED_HOST, ResearchCanvasDataError, read_source

FRED_CLI = "USALOLITOAASTSAM"
OECD_KEY = "USA.M.LI.IX._Z.AA.IX._Z.H"
OECD_DATA = (
    "https://sdmx.oecd.org/public/rest/data/OECD.SDD.STES,DSD_STES%40DF_CLI,4.1/"
    + OECD_KEY
)
OECD_EXPLORER = (
    "https://data-explorer.oecd.org/vis?df%5Bag%5D=OECD.SDD.STES"
    "&df%5Bds%5D=dsDisseminateFinalDMZ&df%5Bid%5D=DSD_STES%40DF_CLI"
    "&df%5Bvs%5D=4.1&dq=USA.M.LI...AA...H"
)
FRED_TABLE = f"{FRED_HOST}/data/{FRED_CLI}"

_OECD_DIMENSIONS = dict(zip(
    ("REF_AREA", "FREQ", "MEASURE", "UNIT_MEASURE", "ACTIVITY", "ADJUSTMENT",
     "TRANSFORMATION", "TIME_HORIZ", "METHODOLOGY"),
    OECD_KEY.split("."), strict=True,
))


def _oecd_rows(raw: str, first: date, through: date) -> list[dict]:
    records = csv.DictReader(io.StringIO(raw.lstrip("\ufeff")))
    rows = {}
    for record in records:
        if any(record.get(key) != code for key, code in _OECD_DIMENSIONS.items()):
            continue
        if record.get("UNIT_MULT") != "0" or record.get("OBS_STATUS") in {"M", "D"}:
            continue
        month = record.get("TIME_PERIOD") or ""
        if not re.fullmatch(r"\d{4}-\d{2}", month):
            continue
        try:
            observed = date.fromisoformat(f"{month}-01")
            value = float(record["OBS_VALUE"])
        except (KeyError, TypeError, ValueError):
            continue
        if first <= observed <= through and math.isfinite(value):
            key = observed.isoformat()
            if key in rows and rows[key] != value:
                raise ResearchCanvasDataError("동일 관측월의 OECD 관측값이 서로 다릅니다.")
            rows[key] = value
    return [{"date": day, "value": rows[day]} for day in sorted(rows)]


def _from_oecd(first: date, through: date) -> list[dict]:
    raw = read_source(OECD_DATA, params={
        "startPeriod": first.strftime("%Y-%m"),
        "endPeriod": through.strftime("%Y-%m"),
        "dimensionAtObservation": "AllDimensions",
        "format": "csvfile",
    }, max_bytes=128 * 1024)
    return _oecd_rows(raw, first, through)


def _from_fred(first: date, through: date) -> tuple[list[dict], str | None]:
    # The FRED table and provider update timestamp come from the same publication.
    raw = read_source(FRED_TABLE, max_bytes=512 * 1024)
    return _fred_rows(raw, first, through)


def _fred_rows(raw: str, first: date, through: date) -> tuple[list[dict], str | None]:
    page = BeautifulSoup(raw, "html.parser")
    rows = []
    updated = None
    for row in page.select("tr"):
        headings = row.find_all("th", recursive=False)
        values = row.find_all("td", recursive=False)
        if len(headings) != 1 or len(values) != 1:
            continue
        heading, value = headings[0].get_text(strip=True), values[0].get_text(strip=True)
        if heading == "Last Updated":
            match = re.match(r"(\d{4}-\d{2}-\d{2})\b", value)
            updated = match[1] if match else None
        elif re.fullmatch(r"\d{4}-\d{2}-01", heading):
            try:
                observed = date.fromisoformat(heading)
                number = float(value)
            except ValueError:
                continue
            if first <= observed <= through and math.isfinite(number):
                rows.append({"date": heading, "value": number})
    return sorted(rows, key=lambda row: row["date"]), updated


async def _read_snapshot(reader, first: date, through: date, fallback):
    try:
        return await asyncio.to_thread(reader, first, through)
    except ResearchCanvasDataError:
        return fallback


async def cli_comparison() -> dict:
    """Capture each provider independently. Keep revised and stale observations distinct."""
    fetched = datetime.now(UTC).date()
    # An incomplete observation month must not enter the checklist.
    through = date.fromordinal(fetched.replace(day=1).toordinal() - 1)
    first = date(through.year - 1, through.month, 1)
    oecd_rows, (fred_rows, fred_updated) = await asyncio.gather(
        _read_snapshot(_from_oecd, first, through, []),
        _read_snapshot(_from_fred, first, through, ([], None)),
    )
    fred_by_day = {row["date"]: row["value"] for row in fred_rows}
    common = [
        [row["date"], row["value"], fred_by_day[row["date"]],
         round(row["value"] - fred_by_day[row["date"]], 5)]
        for row in oecd_rows if row["date"] in fred_by_day
    ]
    return {
        "fetched": fetched.isoformat(),
        "oecd": oecd_rows,
        "fred": fred_rows,
        "fredUpdated": fred_updated if fred_updated and fred_updated <= fetched.isoformat() else None,
        "common": common[-12:],
    }
