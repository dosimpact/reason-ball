from graph.agents.research_canvas_agent.nodes.openui.panels.sec_fiscal_views import (
    fiscal_view,
    requested_quarterly_net_income,
    requested_quarterly_revenue,
    ttm_per_panel,
)

SOURCE = "https://www.sec.gov/Archives/edgar/data/789019/000119312526323660/msft-20260630.htm"


def annual(end, revenue, income):
    return {"periodEnd": end, "revenue": revenue, "operatingIncome": income, "filingUrl": SOURCE}


def segment(end, member, revenue):
    return {"periodEnd": end, "member": member, "segment": member, "value": revenue, "filingUrl": SOURCE}


def test_annual_trend_uses_two_axes_and_discloses_short_coverage():
    title, parts = fiscal_view(
        "annual_metrics", "MSFT",
        {"annualFinancials": [annual("2026-06-30", 10e9, 2e9)],
         "rows": [{"periodEnd": "2026-09-30", "value": 5e9}]},
    )
    content = "\n".join(parts)
    assert "MSFT" in title and "1/3개 확인" in content
    assert 'Chart("bar",' in content
    assert '"매출 (십억 USD)": 10.0, "영업이익률 (%)": 20.0' in content
    assert '["영업이익률 (%)"],false,{"series": ["영업이익률 (%)"], "format": "percent"}' in content
    assert "2026-09-30" not in content


def test_comparison_keeps_company_periods_and_does_not_substitute_quarter():
    _, parts = fiscal_view("annual_growth", "AAPL", {
        "annualFinancials": [annual("2025-09-27", 10e9, 2e9), annual("2026-09-26", 12e9, 3e9)],
        "rows": [{"periodEnd": "2026-10-25", "value": 5e9}],
    })
    content = "\n".join(parts)
    assert '"2025-09-27","2026-09-26",10.0,12.0,20.0,25.0' in content
    assert "2026-10-25" not in content

    _, parts = fiscal_view("annual_growth", "AAPL", {
        "annualFinancials": [annual("2025-09-27", 10e9, 2e9), annual("2026-09-26", 12e9, 3e9)],
    }, through="2025-12-31")
    assert "확인하지 못했습니다" in parts[0]


def test_segment_growth_requires_both_period_totals_to_reconcile():
    previous, current = "2025-06-30", "2026-06-30"
    consolidated = [annual(previous, 100e6, None), annual(current, 140e6, None)]
    segments = [
        segment(previous, "Cloud", 65e6), segment(previous, "Devices", 35e6),
        segment(current, "Cloud", 100e6), segment(current, "Devices", 40e6),
    ]
    _, parts = fiscal_view("annual_segments", "MSFT", {"annualFinancials": consolidated, "annualSegments": segments})
    assert "최대 증가액 Cloud +35백만 USD" in parts[0]
    assert '"회사 전체",100.0,140.0,40.0' in parts[1]

    _, parts = fiscal_view("annual_segments", "MSFT", {"annualFinancials": consolidated, "annualSegments": segments[:-1]})
    assert "비교 자료를 확보하지 못했습니다" in parts[1]
    assert "Cloud" not in "".join(parts)


def test_quarterly_revenue_route_preserves_the_requested_scope():
    assert requested_quarterly_revenue("AAPL 분기 매출을 표로 보여줘") == ("AAPL", 8)
    assert requested_quarterly_revenue("Apple(AAPL)의 최근 세 분기 매출을 표로 보여줘") == ("AAPL", 3)
    assert requested_quarterly_revenue("Show NVDA revenue for the last 6 quarters") == ("NVDA", 6)
    assert requested_quarterly_revenue("AAPL과 MSFT의 분기 매출 비교 표") is None
    assert requested_quarterly_revenue("AAPL 2025년 1분기 매출을 표로 보여줘") is None
    assert requested_quarterly_revenue("AAPL 분기 매출과 순이익을 표로 보여줘") is None
    assert requested_quarterly_revenue("AAPL 공시가 없으면 수집하고 분기 매출 표를 보여줘") is None


def test_quarterly_net_income_route_preserves_the_requested_scope():
    assert requested_quarterly_net_income("AAPL의 최근 4개 공시 분기 순이익을 표로 보여줘") == ("AAPL", 4)
    assert requested_quarterly_net_income("AAPL 분기 주당순이익 표") is None
    assert requested_quarterly_net_income("AAPL과 MSFT의 분기 순이익 비교 표") is None
    assert requested_quarterly_net_income("AAPL의 분기 매출과 순이익을 표로 보여줘") is None
    assert requested_quarterly_net_income("Download missing AAPL filings and show quarterly net income in a table") is None


def test_ttm_per_calculates_only_from_the_four_displayed_contiguous_quarters():
    rows = [
        {
            "metric": "dilutedEps", "unit": "USD/shares", "value": value,
            "periodStart": start, "periodEnd": end, "filed": filed,
            "form": "10-Q", "filingUrl": SOURCE,
        }
        for start, end, filed, value in [
            ("2025-10-01", "2025-12-31", "2026-02-10", 1),
            ("2026-01-01", "2026-03-31", "2026-05-10", 2),
            ("2026-04-01", "2026-06-30", "2026-08-10", 3),
            ("2026-07-01", "2026-09-30", "2026-11-10", 4),
        ]
    ]
    price = {
        "symbol": "MSFT", "currency": "USD", "as_of": "2026-11-15",
        "bars": [{"close": 80}], "source_url": "https://finance.yahoo.com/quote/MSFT/history/",
    }
    items, result = ttm_per_panel(price, {"ticker": "MSFT", "rows": rows})
    assert "TTM PER 8.00배" in result
    assert "10.00 USD/주" in result
    assert all(row["periodEnd"] in items[2] and row["filed"] in items[2] for row in rows)

    rows[1]["periodStart"] = "2026-01-02"
    _, result = ttm_per_panel(price, {"ticker": "MSFT", "rows": rows})
    assert "TTM PER 산출 불가" in result


def test_fiscal_plan_does_not_override_a_quarterly_measure():
    from graph.agents.research_canvas_agent.nodes.openui.panels.sec_fiscal_views import (
        requested_fiscal_view,
    )
    from graph.agents.research_canvas_agent.nodes.plan_views import (
        sec_metric_view,
    )

    quarter = "AAPL의 최근 네 분기 순이익만 표로 보여줘."
    assert requested_fiscal_view(quarter, "annual_metrics") is None
    assert requested_fiscal_view("MSFT 최근 세 회계연도 매출과 영업이익률", "annual_metrics") == "annual_metrics"
    assert requested_fiscal_view("MSFT의 사업 부문별 전년 대비 매출 증가액", "annual_segments") == "annual_segments"
    assert requested_fiscal_view("AAPL 최근 공시의 핵심 변화", "annual_metrics") is None
    assert "요청한 4개 분기 중" in sec_metric_view(quarter, "company")


def test_quarter_evidence_uses_reported_fiscal_year_distinct_from_period_date():
    from domains.research_canvas.data import _collect_local_facts, _period_facts
    from graph.agents.research_canvas_agent.nodes.deep_research import (
        _sec_rows,
    )

    facts = [
        {"localName": "DocumentFiscalPeriodFocus", "normalizedValue": "Q2"},
        {"localName": "DocumentFiscalYearFocus", "normalizedValue": "2027"},
        {
            "localName": "Revenues",
            "conceptQName": "{http://fasb.org/us-gaap/2026}Revenues",
            "normalizationStatus": "ok",
            "normalizedValue": "96221000000",
            "period": {"startDate": "2026-04-27", "endDate": "2026-07-26"},
            "unit": {"numerator": ["{http://www.xbrl.org/2003/iso4217}USD"], "denominator": []},
        },
    ]
    filing = {"reportDate": "2026-07-26", "filingDate": "2026-08-26", "formType": "10-Q",
              "accessionNo": "0001045810-26-000075"}
    gathered = {}
    _collect_local_facts(gathered, facts, filing)
    result = _sec_rows({"rows": _period_facts(gathered)})
    row = result["rows"][0]
    assert row["fiscalYear"] == 2027
    assert row["fiscalQuarter"] == "Q2"
    assert row["periodEnd"] == "2026-07-26"
    assert row["filed"] == "2026-08-26"


def test_overview_only_uses_same_issuer_standalone_quarter_after_annual():
    from graph.agents.research_canvas_agent.nodes.openui.panels.sec_fiscal_views import overview_quarter

    filing = {"form":"10-Q", "reportDate":"2026-06-30", "filingDate":"2026-07-21", "sourceUrl":SOURCE}
    row = {"periodStart":"2026-04-01", "periodEnd":"2026-06-30", "unit":"USD",
           "revenue": 125e6, "operatingIncome": -7e6, "filingUrl":SOURCE}
    data = {"ticker":"XYZ", "status":"ready", "filing":filing,
            "rows":[{**row, "periodStart":"2026-01-01", "revenue":250e6},row]}
    obs = {"q":{"tool":"read_filing_report","payload":data},
           "event":{"tool":"read_filing_report","payload":{**data,"filing":{**filing,"form":"8-K"}}}}
    panel = overview_quarter("XYZ",obs)
    assert panel and "125.0" in panel and "-7.0" in panel and "250.0" not in panel
    assert "10-Q" in panel and "2026-07-21" in panel and SOURCE in panel
    assert overview_quarter("OTHER",obs) is None
    assert overview_quarter("XYZ",{"event":obs["event"]}) is None
    obs["annual"]={"tool":"read_filing_report","payload":{**data,"filing":{"form":"10-K","reportDate":"2026-12-31"}}}
    assert overview_quarter("XYZ",obs) is None
