from datetime import date

import pytest

from domains.research_canvas.sec_revenue import reported_revenue, revenue_window
from graph.agents.research_canvas_agent.nodes.openui.panels.sec_fiscal_views import (
    quarterly_revenue_panels,
)

CIK = "0000000197"
TAG = "RevenueFromContractWithCustomerExcludingAssessedTax"
Q3 = {"start": "2024-07-01", "end": "2025-03-31", "form": "10-Q", "filed": "2025-04-20",
          "accn": "0000000197-25-000001", "val": 700, "fy": 2025, "fp": "Q3"}
ANNUAL = {"start": "2024-07-01", "end": "2025-06-30", "form": "10-K", "filed": "2025-08-01",
              "accn": "0000000197-25-000002", "val": 1000, "fy": 2025, "fp": "FY"}
AMENDED = dict(ANNUAL, form="10-K/A", filed="2025-08-04", accn="0000000197-25-000003", val=1100)
DIRECT = dict(AMENDED, start="2025-04-01", val=405)


def _reports(*facts, tag=TAG, unit="USD", through=None):
    filings = [
        {"accession": item["accn"], "form": item["form"], "end": date.fromisoformat(item["end"]),
             "filed": date.fromisoformat(item["filed"])}
        for item in facts
    ]
    return reported_revenue(CIK, {tag: {"units": {unit: facts}}}, filings, through)


def test_annual_less_same_year_nine_months_with_amendment_and_both_sources():
    row, = _reports(AMENDED, Q3, ANNUAL)
    assert (row["periodStart"], row["periodEnd"], row["fiscalQuarter"], row["value"]) == (
        "2025-04-01", "2025-06-30", "Q4", 400)
    assert AMENDED["accn"] in row["filingUrl"]
    assert Q3["accn"] in row["nineMonthUrl"]
    assert row["annualValue"] == 1100 and row["nineMonthValue"] == 700
    initial, = _reports(AMENDED, Q3, ANNUAL, through=date(2025, 8, 2))
    assert initial["value"] == 300
    direct, = _reports(AMENDED, Q3, ANNUAL, DIRECT)
    assert direct["value"] == 405 and "nineMonthUrl" not in direct


@pytest.mark.parametrize("change", [
    {"start": "2024-07-02"}, {"fy": 2024}, {"fp": "Q2"}, {"end": "2025-02-01"},
    {"accn": "bad"}, {"filed": "2025-01-01"}, {"val": float("nan")}, {"val": True},
])
def test_do_not_mix_incompatible_inputs(change):
    assert not _reports(dict(Q3, **change), ANNUAL)


def test_no_eps_subtraction_or_unit_mismatch_or_unverified_sources():
    assert not _reports(ANNUAL, Q3, tag="EarningsPerShareDiluted", unit="USD/shares")
    assert not _reports(ANNUAL, Q3, unit="EUR")
    assert not reported_revenue(CIK, {TAG: {"units": {"USD": [DIRECT]}}}, [], None)


def test_yoy_uses_actual_period_and_not_position_or_comparative_filing_year():
    now, = _reports(AMENDED, Q3)
    past = dict(now, periodStart="2024-04-01", periodEnd="2024-06-30", fiscalYear=2024, value=320, annualValue=1020)
    wrong = dict(past, periodStart="2024-07-01", periodEnd="2024-09-30", fiscalYear=2025, fiscalQuarter="Q1", value=50, annualValue=750)
    snapshot = {"rows": [now, wrong, past]}
    rows, missing = revenue_window(snapshot, 1)
    assert not missing and rows[0]["yoyPct"] == 25
    panels, summary = quarterly_revenue_panels("XX", 1, snapshot)
    table = panels[0][1][0]
    assert str(Q3["accn"]) in table and str(AMENDED["accn"]) in table
    assert "25.00%" in summary and "FY2025 Q4" in table
    assert "fiscalYear" not in table and "2,025" not in table
    rows, missing = revenue_window({"rows": [now, wrong]}, 4)
    assert len(missing) == 2 and rows[-1]["yoyPct"] is None


def test_ttm_reuses_selected_close_and_exhibit_only_for_matching_day_symbol_and_basis():
    from graph.agents.research_canvas_agent.nodes.openui.panels.sec_fiscal_views import (
        observed_ttm_inputs,
    )
    close = {
        "ticker": "XX", "rows": [{"date": "2025-09-12", "close": 35.0}], "asOf": "2025-09-12",
        "currency": "USD", "sourceUrl": "https://finance.yahoo.com/quote/XX/history/",
        "autoAdjust": False, "interval": "1d",
    }
    eps = {"ticker": "XX", "metric": "dilutedEps", "through": "2025-09-12", "requestedCount": 4}
    selected = {
        "1": {"tool": "read_market_closes", "payload": close},
        "2": {"tool": "read_sec_quarters", "payload": eps},
    }
    matched = observed_ttm_inputs("XX", selected)
    assert matched is not None
    price, snapshot = matched
    assert price["bars"] == close["rows"] and snapshot is eps
    assert observed_ttm_inputs("XY", selected) is None
    close["autoAdjust"] = True
    assert observed_ttm_inputs("XX", selected) is None
    close["autoAdjust"] = False
    eps["through"] = "2025-09-13"
    assert observed_ttm_inputs("XX", selected) is None
