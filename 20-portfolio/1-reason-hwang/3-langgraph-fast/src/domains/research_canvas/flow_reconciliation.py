"""Reconcile company-defined trailing free cash flow with the gross investment convention."""

import re
from datetime import date

from bs4 import BeautifulSoup

from .data import read_source
from .sec_quarters import _exhibit


def _amounts(line):
    items = re.findall(
        r"(?<!\w)(?:\(\s*[\d,]+(?:\.\d+)?\s*\)|-?\d[\d,]*(?:\.\d+)?|—)(?!\w)", line
    )
    return [
        float(
            item.replace("(", "-")
            .replace(")", "")
            .replace(",", "")
            .replace(" ", "")
            .replace("—", "0")
        )
        for item in items
    ]


def parse_bridge(raw, end, totals):
    day = date.fromisoformat(end)
    for table in BeautifulSoup(raw, "lxml").find_all("table"):
        rows = [" ".join(row.stripped_strings).lower() for row in table.find_all("tr")]
        heading = " ".join(rows[:4])
        if not re.search(
            r"(trailing )?(twelve|12) months ended "
            + day.strftime("%B").lower()
            + r"\s+0?"
            + str(day.day)
            + r"\b",
            heading,
        ):
            continue
        if (
            not re.search(rf"{day.year}\s+{day.year - 1}\b", heading)
            or "in millions" not in heading
        ):
            continue
        columns = {}
        for line in rows:
            for key, pattern in [
                ("cfo", r"^net cash (?:provided by|from) operating activities"),
                (
                    "capex",
                    r"^(?:total )?purchases of property(?:,? plant)? and equipment",
                ),
                (
                    "sales",
                    r"^proceeds from (?:the )?sale of property(?:,? plant)? and equipment",
                ),
                ("fcf", r"^free cash flow\s"),
            ]:
                if re.search(pattern, line):
                    fields = _amounts(line)
                    if len(fields) >= 2:
                        columns[key] = fields[-2:]
        if len(columns) != 4:
            continue
        lines = []
        for i, (period, cfo, capex) in enumerate(totals):
            receipts = columns["sales"][i]
            reported = columns["fcf"][i]
            if (
                abs(columns["cfo"][i] - cfo) > 0.5
                or abs(columns["capex"][i] + capex) > 0.5
                or receipts < 0
                or abs(cfo - capex + receipts - reported) > 0.5
            ):
                break
            lines.append(
                f"{period} TTM (USD 백만) · 표준 FCF {cfo - capex:,.2f} + 자산 처분대금 {receipts:,.2f} = 회사 발표 {reported:,.2f}."
            )
        if len(lines) == len(totals):
            return lines
    return []


def disclosure_bridge(company):
    candidate = company.get("release")
    if not candidate:
        return [], None
    url = _exhibit(*candidate)
    if not url:
        return [], None
    raw = read_source(url, sec=True, max_bytes=5 * 1024 * 1024)
    rows = company["rows"]
    totals = [
        (
            part[-1]["end"],
            sum(r["cfo"] for r in part) / 1e6,
            sum(r["capex"] for r in part) / 1e6,
        )
        for part in [rows[-4:], rows[-8:-4]]
    ]
    return parse_bridge(raw, rows[-1]["end"], totals), url
