from datetime import date

import pytest

from domains.research_canvas import filing_events as events


@pytest.fixture
def public_filing(monkeypatch):
    cik = "0000001234"
    period = date(2025, 9, 30)
    mdna_link = "https://www.sec.gov/Archives/edgar/data/1234/000000123425000023/q.htm"
    exhibit_link = "https://www.sec.gov/Archives/edgar/data/1234/000000123425000024/ex99.htm"
    company = {
        "link": f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json",
        "rows": [{"end": period.isoformat()}],
    }
    periodic = {
        "end": period, "filed": date(2025, 11, 7), "form": "10-Q",
        "accession": "0000001234-25-000023", "primary": "q.htm", "items": "",
    }
    release = {
        "end": date(2025, 11, 5), "filed": date(2025, 11, 5), "form": "8-K",
        "accession": "0000001234-25-000024", "primary": "k.htm", "items": "2.02,9.01",
    }
    monkeypatch.setattr(events, "_filings", lambda company_cik, cutoff: [
        item for item in (periodic, release)
        if item["filed"] <= cutoff and company_cik == cik
    ])
    monkeypatch.setattr(events, "_exhibit", lambda *_: exhibit_link)
    return company, mdna_link, exhibit_link


def test_events_use_dated_sources_and_keep_reported_amounts_as_scoped_quotes(public_filing, monkeypatch):
    company, mdna_link, exhibit_link = public_filing
    pages = {
        mdna_link: """<body><p>Item 1. Financial Statements</p>
        <p>We recorded a cybersecurity incident charge of $500 million.</p>
        <p>Item 2. Management's Discussion and Analysis</p>
        <p>We recorded a $9 million one-time restructuring charge related to warehouse closures.</p>
        <p>Item 3. Quantitative and Qualitative Disclosures</p>
        <p>We incurred an impairment charge of $900 million.</p>
        </body>""",
        exhibit_link: """<body><h1>Financial Results for the Quarter Ended September 30, 2025</h1>
        <p>The Delivery segment operating income increased to $18 million, driven by higher order density.</p>
        <p>Customer compensation costs may increase by $12 million due to a potential system outage.</p>
        </body>""",
    }
    monkeypatch.setattr(events, "read_source", lambda url, **kw: pages[url])
    notes, sources = events.filing_events(company, "2025-11-10")
    text = " ".join(notes)
    assert len(sources) == 2
    assert ["10-Q MD&A · 제출 2025-11-07", mdna_link] in sources
    assert ["8-K Exhibit 99.1 · 제출 2025-11-05", exhibit_link] in sources
    assert "2025-09-30 기준" in text and "$9 million" in text and "$18 million" in text
    assert "일회성으로 분류" in text and "반복성 미분류" in text
    assert "재가산하거나 차감하지 않았습니다" in text
    assert "$900" not in text and "$500" not in text and "$12" not in text


def test_wrong_period_future_metadata_hidden_incidents_and_missing_amounts_do_not_surface(public_filing, monkeypatch):
    company, mdna_link, exhibit_link = public_filing
    pages = {
        mdna_link: """<body><p>Item 2. Management's Discussion and Analysis</p>
        <p style="DISPLAY: none">We incurred a $61 million charge for the data breach.</p>
        <p hidden>We recorded a $24 million impairment charge.</p>
        <p>We detected a vulnerability during internal tests.</p>
        <p>We did not incur $90 million in litigation expenses.</p>
        </body>""",
        exhibit_link: """<body><h1>Results for the Quarter Ended June 30, 2025</h1>
        <p>We recognized restructuring charges of $17 million due to redundant capacity.</p></body>""",
    }
    monkeypatch.setattr(events, "read_source", lambda url, **kw: pages[url])
    assert events.filing_events(company, "2025-11-10") == ([], [])
    assert events.filing_events(company, "2025-11-04") == ([], [])


def test_unknown_source_and_conflicting_company_identity_are_skipped():
    company = {"link": "https://data.sec.gov.not-example.com/api/xbrl/companyfacts/CIK0000001234.json",
               "rows": [{"end": "2025-09-30"}]}
    assert events.filing_events(company, "2025-10-30") == ([], [])
