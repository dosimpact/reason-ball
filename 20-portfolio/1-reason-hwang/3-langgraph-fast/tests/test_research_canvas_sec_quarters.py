from datetime import date
from unittest.mock import AsyncMock

from domains.research_canvas import sec_quarters as sec

import pytest


Q4 = date(2026, 9, 26)
ACCESSION = "0000320193-26-000024"
EXHIBIT_NAME = "earnings.htm"
BASE = "https://www.sec.gov/Archives/edgar/data/320193/000032019326000024"
PRESS_RELEASE = """
<div>Condensed Consolidated Statements of Operations (Unaudited)</div>
<div>(In millions, except per-share amounts)</div>
<table>
<tr><td></td><td>Three Months Ended</td><td>Twelve Months Ended</td></tr>
<tr><td></td><td>September 26, 2026</td><td>September 27, 2025</td></tr>
<tr><td>Net income</td><td>$</td><td>30,711</td><td>$</td><td>27,466</td></tr>
<tr><td>Earnings per share:</td></tr>
<tr><td>Basic</td><td>$</td><td>2.11</td></tr>
<tr><td>Diluted</td><td>$</td><td>2.10</td></tr>
<tr><td>Shares used in computing earnings per share:</td></tr>
<tr><td>Diluted</td><td>14,630,318</td></tr>
</table>
"""


def test_quarterly_exhibit_uses_only_reported_current_period_amounts():
    assert sec._statement_quarter(PRESS_RELEASE, Q4, "netIncome") == 30_711_000_000
    assert sec._statement_quarter(PRESS_RELEASE, Q4, "dilutedEps") == 2.10
    assert sec._statement_quarter(PRESS_RELEASE, date(2025, 9, 27), "netIncome") is None
    missing = PRESS_RELEASE.replace("30,711", "")
    assert sec._statement_quarter(missing, Q4, "netIncome") is None
    wrong_duration = PRESS_RELEASE.replace("Three Months Ended", "Nine Months Ended")
    assert sec._statement_quarter(wrong_duration, Q4, "dilutedEps") is None
    wrong_units = PRESS_RELEASE.replace("In millions", "In thousands")
    assert sec._statement_quarter(wrong_units, Q4, "netIncome") is None


def test_quarterly_exhibit_restricts_url_to_the_matching_accession(monkeypatch):
    def decode(link):
        source = f"<?xml version='1.0' encoding='ASCII'?><table><tr><td>99.1</td><td><a href='{link}'>Earnings</a></td></tr></table>"
        monkeypatch.setattr(sec, "read_source", lambda *args, **kwargs: source)
        return sec._exhibit(BASE, "primary.htm")

    assert decode(EXHIBIT_NAME) == f"{BASE}/{EXHIBIT_NAME}"
    assert decode("/Archives/edgar/data/320193/000032019326000024/earnings.htm") == f"{BASE}/{EXHIBIT_NAME}"
    assert decode("../other.htm") is None
    assert decode("https://other.example/earnings.htm") is None


def test_public_quarters_match_companyfacts_and_issuer_exhibit(monkeypatch):
    annual_accession = "0000320193-26-000026"
    annual_end = Q4.isoformat()
    quarters = [
        ("2025-09-28", "2025-12-27", "2026-01-30", "0000320193-26-000006", 2.84),
        ("2025-12-28", "2026-03-28", "2026-05-01", "0000320193-26-000013", 2.01),
        ("2026-03-29", "2026-06-27", "2026-07-31", "0000320193-26-000020", 2.02),
    ]
    net_income = {"start": "2025-09-28", "end": annual_end, "filed": "2026-11-03",
                  "accn": annual_accession, "form": "10-K", "val": 132175000000}
    later_revision = {"start": quarters[2][0], "end": quarters[2][1], "filed": "2026-12-20",
                      "accn": "0000320193-26-000100", "form": "10-Q/A", "val": 8.00}
    facts = {
        "NetIncomeLoss": {"units": {"USD": [net_income]}},
        "EarningsPerShareDiluted": {"units": {"USD/shares": [
            *[dict(start=start, end=end, filed=filed, accn=accession, form="10-Q", val=value)
              for start, end, filed, accession, value in quarters],
            later_revision,
        ]}},
    }
    filings = [
        ("10-K/A", "0000320193-26-000098", annual_end, "2026-11-26", "amendment.htm", ""),
        ("10-K", annual_accession, annual_end, "2026-11-03", "annual.htm", ""),
        ("8-K", ACCESSION, "2026-11-02", "2026-11-02", "primary.htm", "2.02,9.01"),
        *[("10-Q", accession, end, filed, "quarter.htm", "") for _, end, filed, accession, _ in quarters],
    ]
    recent = dict(zip(("form", "accessionNumber", "reportDate", "filingDate", "primaryDocument", "items"), zip(*filings), strict=True))
    monkeypatch.setattr(sec, "sec_symbols", lambda: [{"ticker": "AAPL", "cik": "0000320193"}])
    monkeypatch.setattr(sec, "read_sec_json", lambda url:
        {"filings": {"recent": recent}} if "/submissions/" in url else {"facts": {"us-gaap": facts}}
    )
    monkeypatch.setattr(sec, "_exhibit", lambda *args: f"{BASE}/{EXHIBIT_NAME}")
    monkeypatch.setattr(sec, "read_source", lambda *args, **kwargs: PRESS_RELEASE)
    result = sec._public_quarters("AAPL", "dilutedEps", 4, date(2026, 12, 1))
    assert [(row["value"], row["form"]) for row in result["rows"]] == [
        (2.1, "8-K"), (2.02, "10-Q"), (2.01, "10-Q"), (2.84, "10-Q"),
    ]
    assert result["rows"][0]["filingUrl"] == f"{BASE}/{EXHIBIT_NAME}"
    assert result["rows"][0]["periodStart"] == "2026-06-28"
    assert len(result["quarterlyFilings"]) == 4
    calendar = result["quarterlyFilings"][0]
    assert calendar["form"] == "10-K" and calendar["filed"] == "2026-11-03"
    assert calendar["accession"] == annual_accession
    assert calendar["amendments"][0]["filed"] == "2026-11-26"
    assert result["rows"][0]["filed"] == "2026-11-02"
    assert result["rows"][0]["accession"] != calendar["accession"]
    assert result["submissionsUrl"] == "https://data.sec.gov/submissions/CIK0000320193.json"
    assert result["asOf"] == annual_end and result["sourceUrl"] == result["rows"][0]["filingUrl"]
    from domains.research_canvas.data import trailing_eps
    price = {"currency": "USD", "symbol": "AAPL", "as_of": "2026-12-01", "bars": [{"close": 89.7}]}
    matched = trailing_eps(price, result)
    assert matched is not None and matched["ratio"] == pytest.approx(10)
    monkeypatch.setattr(sec, "_exhibit", lambda *args: None)
    unavailable = sec._public_quarters("AAPL", "dilutedEps", 4, date(2026, 12, 1))
    assert len(unavailable["rows"]) == 3 and trailing_eps(price, unavailable) is None


@pytest.mark.asyncio
async def test_public_quarter_provider_failure_preserves_local_reader(monkeypatch):
    monkeypatch.setenv("SEC_USER_AGENT", "Research tests")
    reader = AsyncMock(return_value={"rows": []})
    monkeypatch.setattr(sec, "read_sec", reader)
    def unavailable(*args):
        raise sec.ResearchCanvasDataError("unavailable")
    monkeypatch.setattr(sec, "_public_quarters", unavailable)
    assert await sec.read_sec_quarters("aapl", "netIncome", 4) == {"rows": []}
    reader.assert_awaited_once_with("AAPL")
