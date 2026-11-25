"""Verify model-proposed series IDs and measurement units against FRED."""

import re
from datetime import date
from functools import lru_cache

from bs4 import BeautifulSoup

from .data import FRED_HOST, ResearchCanvasDataError, read_source


@lru_cache(maxsize=256)
def _metadata(series: str, _day: date) -> dict:
    url = f"{FRED_HOST}/series/{series}"
    page = BeautifulSoup(read_source(url, max_bytes=512 * 1024), "html.parser")
    heading = page.select_one("h1")
    unit = page.select_one(".series-meta-value-units")
    frequency = page.select_one(".series-meta-value-frequency")
    if not (heading and unit and frequency):
        return {}
    name = heading.get_text(" ", strip=True)
    if not name.endswith(f"({series})"):
        return {}
    adjustment = page.find(string=lambda t: t and t.strip() in {"Seasonally Adjusted", "Not Seasonally Adjusted"})
    return {
        **({"seasonalAdjustment": adjustment.strip()} if adjustment else {}),
        "title": name, "sourceUrl": url,
        "unit": unit.get_text(" ", strip=True),
        "frequency": frequency.get_text(" ", strip=True).rstrip(","),
    }


def resolve_series(series: str) -> dict:
    if not re.fullmatch(r"[A-Z0-9_-]{1,50}", series):
        return {}
    try:
        return _metadata(series, date.today()).copy()
    except ResearchCanvasDataError:
        return {}
