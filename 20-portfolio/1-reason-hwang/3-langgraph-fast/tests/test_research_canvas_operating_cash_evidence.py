from datetime import date

import pytest

from domains.research_canvas import filing_events as events
from domains.research_canvas.event_digest import digest


@pytest.fixture
def period_report(monkeypatch):
    cik = "0000004321"
    company = {
        "link": f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json",
        "rows": [{"end": "2025-09-30"}],
    }
    correct = {
        "end": date(2025, 9, 30),
        "filed": date(2025, 11, 6),
        "form": "10-Q",
        "accession": "0000004321-25-000021",
        "primary": "period.htm",
        "items": "",
    }
    release = {
        **correct,
        "form": "8-K",
        "accession": "0000004321-25-000020",
        "primary": "release.htm",
        "items": "2.02",
    }
    other = {**correct, "end": date(2025, 6, 30), "primary": "other.htm"}
    monkeypatch.setattr(
        events,
        "_filings",
        lambda got, cutoff: [
            row
            for row in (other, release, correct)
            if got == cik and row["filed"] <= cutoff
        ],
    )

    def no_exhibit(*_):
        pytest.fail("The cash-only lookup must not read an 8-K exhibit")

    monkeypatch.setattr(events, "_exhibit", no_exhibit)
    return (
        company,
        "https://www.sec.gov/Archives/edgar/data/4321/000000432125000021/period.htm",
    )


def test_mdna_cash_only_reads_matched_period_and_preserves_quantified_scope(
    period_report, monkeypatch
):
    company, link = period_report
    read = []

    def primary(url, **kwargs):
        read.append((url, kwargs))
        return """<body><p>Item 2. Management's Discussion and Analysis</p>
        <p>Item 2</p><p>Cash Flows</p>
        <p>Cash from operations increased $1.2 billion to $4.5 billion for the three months ended
        September 30, 2025, primarily due to an increase in cash received from customers and a
        decrease in cash tax payments, partially offset by an increase in cash paid to suppliers.</p>
        <p>We expect cash from operations will increase $50 billion due to cash received from customers.</p>
        <p>Item 3. Quantitative and Qualitative Disclosures</p>
        <p>Cash from operations increased $25 billion due to cash received from customers.</p></body>"""

    monkeypatch.setattr(events, "read_source", primary)
    notes, sources = events.filing_events(
        company, "2025-11-10", operating_cash_only=True
    )
    assert len(read) == 1 and read[0][0] == link
    assert sources == [["10-Q MD&A · 제출 2025-11-06", link]]
    assert len(notes) == 1 and "$1.2 billion" in notes[0]
    assert "$50 billion" not in notes[0] and "$25 billion" not in notes[0]
    point = digest(notes)[0]
    assert "3개월" in point and "1,200백만 USD 증가" in point
    assert (
        "고객 현금 회수 증가" in point
        and "현금 법인세 감소" in point
        and "공급사 현금 지급 증가" in point
    )
    assert link in point


def test_liquidity_fallback_restricts_ttm_driver_to_explanatory_statement(
    period_report, monkeypatch
):
    company, _ = period_report
    monkeypatch.setattr(
        events,
        "read_source",
        lambda *_, **__: (
            """<body>
        <p>Liquidity and Capital Resources</p>
        <p>Cash provided by operating activities was $35.5 billion for the three months ended September 30, 2025.</p>
        <p>The increase in operating cash flow for the trailing twelve months ended September 30, 2025,
        was due to an increase in net income and changes in working capital.</p>
        <p>Cash used in investing activities increased because of equipment purchases.</p>
        <p>Controls and Procedures</p>
        <p>Operating cash flow increased due to an unrelated event and unreconciled charges.</p>
        </body>"""
        ),
    )
    notes, sources = events.filing_events(
        company, "2025-11-10", operating_cash_only=True
    )
    assert len(notes) == 1
    assert "$35.5 billion" not in notes[0] and "equipment purchases" not in notes[0]
    assert "유동성·자본재원" in sources[0][0]
    assert "최근 12개월" in digest(notes)[0]
    assert "순손익 증가" in digest(notes)[0] and "운전자본" in digest(notes)[0]


def test_missing_or_future_period_has_no_evidence(period_report, monkeypatch):
    company, _ = period_report

    def unexpected(*_, **__):
        pytest.fail("No dated period-matched report should be fetched")

    monkeypatch.setattr(events, "read_source", unexpected)
    assert events.filing_events(company, "2025-11-05", operating_cash_only=True) == (
        [],
        [],
    )


def test_tax_cash_driver_is_a_payment_not_a_year_over_year_delta():
    event = (
        "영업현금 변동 요인 · 회사 공시 설명 · 2025-09-30 기준 · "
        "[10-Q MD&A · 제출 2025-11-06](https://www.sec.gov/Archives/edgar/data/4321/report.htm) · "
        "“Cash provided by operating activities was also impacted by $17 million of cash payments for income taxes.”"
    )
    line = digest([event])[0]
    assert "현금 법인세 납부 17백만 USD(납부액이며 전년 대비 증감액은 미제시)" in line
    assert "감소을(를)" not in line
