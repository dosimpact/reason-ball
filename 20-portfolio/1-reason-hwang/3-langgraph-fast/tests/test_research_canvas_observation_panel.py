import json
from unittest.mock import AsyncMock

import pytest

from graph.primary_graphs.research_canvas_agent.node.openui.panels.observation_panel import (
    observation_catalog,
    observation_panel,
)
from graph.primary_graphs.research_canvas_agent.schemas import PanelPlan
from graph.primary_graphs.research_canvas_agent.tools.research import research_sources


def render_panel(payload, **kwargs):
    observations = {"observation_1": {"payload": payload}}
    model = PanelPlan(title="조사 결과", type="observation", observation_id="observation_1", **kwargs)
    return observation_panel(observations, model)


def test_chart_preserves_partial_operating_income_without_inventing_a_zero():
    result = render_panel(
        {"rows": [
            {"periodEnd": "2024-12-31", "revenueBillions": 3},
            {"periodEnd": "2025-12-31", "revenueBillions": 2, "operatingIncomeBillions": -1},
        ]},
        plot="bar", category="periodEnd", value_fields=["revenueBillions", "operatingIncomeBillions"],
    )
    args = json.loads("[" + result.split('Chart(', 1)[1].split(')', 1)[0] + "]")
    assert args[3] == ["revenueBillions", "operatingIncomeBillions"]
    assert [point["operatingIncomeBillions"] for point in args[1]] == [None, -1]


def test_observation_table_links_each_verified_sec_filing():
    source = "https://www.sec.gov/Archives/edgar/data/320193/facts.htm"
    result = render_panel(
        {"rows": [
            {"periodEnd": "2026-03-28", "value": 29.578, "filingUrl": source, "form": "10-Q"},
            {"periodEnd": "2026-06-27", "value": 29.789, "filingUrl": "https://example.com/unverified"},
        ]},
        plot="table", category="periodEnd", value_fields=["value", "filingUrl"],
    )
    assert f'["2026-03-28",29.578,Link("10-Q","{source}")]' in result
    assert '["2026-06-27",29.789,"공시 링크 없음"]' in result


@pytest.mark.asyncio
async def test_drawdown_ranking_preserves_observed_dates_and_sorts_signed_declines(monkeypatch):
    data = {
        "status": "ready",
        "rows": [
            {"period": "2020", "drawdownPct": -20, "peakDate": "2020-02-12", "troughDate": "2020-03-25"},
            {"period": "2022", "drawdownPct": -35, "peakDate": "2022-01-07", "troughDate": "2022-10-18"},
            {"period": "2026 YTD", "drawdownPct": -14, "peakDate": "2026-01-20", "troughDate": "2026-02-09"},
        ],
        "source": "Npay 증권 코스피 일봉",
        "sourceUrl": "https://finance.naver.com/sise/sise_index.naver?code=KOSPI",
        "asOf": "2026-10-10",
        "unavailableYears": [2021],
    }
    monkeypatch.setattr(research_sources.asyncio, "to_thread", AsyncMock(return_value=data))
    observed = await research_sources.kospi_drawdowns.ainvoke({})
    result = render_panel(
        observed, plot="ranking", category="period",
        value_fields=["drawdownPct", "peakDate", "troughDate"], sort_direction="asc", limit=2,
    )
    assert '["period", "drawdownPct", "peakDate", "troughDate"]' in result
    assert '[["2022", -35, "2022-01-07", "2022-10-18"], ["2020", -20,' in result
    assert "2026 YTD" not in result
    assert "2026-10-10" in result
    assert "관측값이 없는 연도 2021" in result
    assert "Npay 증권 코스피 일봉" in result
    assert data["sourceUrl"] in result


def test_filing_composition_uses_all_reported_holdings_as_denominator():
    payload = research_sources.fundsmith_filing.invoke({})
    catalog = observation_catalog({"filing": {"payload": payload, "tool": "fundsmith_filing", "args": {}}})
    assert catalog["filing"]["additiveFields"] == {"rows": ["valueUSD"]}
    result = render_panel(
        payload, plot="composition", category="ticker", value_fields=["valueUSD", "company"], limit=10,
    )
    assert 'Treemap("조사 결과",' in result
    assert '나머지 32개 합계' in result
    assert "전체 42개 합계 12,922,460,889" in result
    assert "상위 10개 합계 비중 54.45%" in result
    assert '["WAT", 995873920, "WATERS CORP", "7.71%"]' in result
    assert "2026-09-30" in result and "2026-11-16" in result
    for source in payload["sources"]:
        assert source["url"] in result


@pytest.mark.parametrize(
    "rows,additive_fields",
    [
        ([{"name": "A", "value": 3}], {}),
        ([{"name": "A", "value": -1}, {"name": "B", "value": 3}], {"rows": ["value"]}),
        ([{"name": "A", "value": 3}, {"name": "B", "value": None}], {"rows": ["value"]}),
        ([{"name": "A", "value": 0}], {"rows": ["value"]}),
        ([{"name": "A", "value": 5}, {"name": "A", "value": 3}], {"rows": ["value"]}),
    ],
)
def test_composition_requires_a_complete_additive_nonnegative_measure(rows, additive_fields):
    result = render_panel(
        {"rows": rows, "additiveFields": additive_fields},
        plot="composition", category="name", value_fields=["value"],
    )
    assert "전체 대비 비중을 계산할 수 없습니다" in result
    assert "Treemap(" not in result
    assert "Table(" in result


def test_curated_rows_are_labeled_as_reference_and_keep_scope():
    result = render_panel(
        {
            "evidenceKind": "curated_reference",
            "scopeNote": "공개 문서 선별 목록",
            "rows": [{"label": "정책 A", "date": "2026-04-02"}],
        },
        category="label", value_fields=["date"],
    )
    assert "선별한 공개 참고자료" in result
    assert "공개 문서 선별 목록" in result
    assert "생성 시점 관측값" not in result


def test_changes_chart_keeps_signed_contributions_and_observation_dates():
    payload = {
        "asOf": "2026-11-18",
        "unit": "십억 USD",
        "rows": [{"date": "2026-11-18", "Fed": 200}],
        "changes": [
            {"date": "2026-11-11", "Fed": 5, "TGA": -2, "RRP": 1},
            {"date": "2026-11-18", "Fed": -1, "TGA": 4, "RRP": 0},
        ],
    }
    result = render_panel(
        payload, dataset="changes", plot="bar", category="date", value_fields=["Fed", "TGA", "RRP"],
    )
    assert '["date", "Fed", "TGA", "RRP"]' in result
    assert '[["2026-11-11", 5, -2, 1], ["2026-11-18", -1, 4, 0]]' in result
    assert 'Chart("bar"' in result
    assert "십억 USD" in result
    rejected = render_panel(
        payload, dataset="changes", plot="composition", category="date", value_fields=["TGA"],
    )
    assert "전체 대비 비중을 계산할 수 없습니다" in rejected
    assert "Treemap(" not in rejected


@pytest.mark.parametrize(
    "direction,limit,expression",
    [
        ("asc", 3, "@Take(block1_kospi_data.top,3)"),
        ("asc", 12, '@Take(@Sort(block1_kospi_data.rows,"drawdownPct","asc"),12)'),
        ("desc", None, '@Sort(block1_kospi_data.rows,"drawdownPct","desc")'),
    ],
)
def test_live_kospi_ranking_refresh_keeps_requested_order_and_fields(direction, limit, expression):
    from graph.primary_graphs.research_canvas_agent.node.openui.panels.kospi_mdd import (
        kospi_ranking_panel,
    )

    panel = PanelPlan(
        title="낙폭 순위", type="observation", plot="ranking", category="period",
        observation_id="observation_1", value_fields=["drawdownPct", "year", "peakDate", "troughDate", "event"],
        sort_direction=direction, limit=limit,
    )
    assert kospi_ranking_panel("block1", {"tool": "other"}, panel) is None
    lines = kospi_ranking_panel("block1", {"tool": "kospi_drawdowns"}, panel)
    assert lines is not None
    query, rank, view = lines
    assert query.startswith('block1_kospi_data = Query("research_canvas_kospi_mdd",{},')
    assert rank == f"block1_kospi_rank = {expression}"
    assert "row.period,row.drawdownPct,row.peakDate,row.troughDate,row.event" in view
    assert "block1_kospi_data.firstDate" in view and "block1_kospi_data.fetchedAt" in view
    assert "YTD" in view
    assert "row.eventDate" in view and "row.eventUrl" in view
    assert "Action([@Run(block1_kospi_data)])" in view



def _quarterly_row(start, end, member, value, **extras):
    return {
        "periodStart": start, "periodEnd": end, "axis": "StatementBusinessSegmentsAxis",
        "member": member, "tag": "Revenues", "unit": "USD", "value": value, "form": "10-Q",
        "filed": "2026-08-26",
        "filingUrl": "https://www.sec.gov/Archives/edgar/data/1045810/000104581026000075/0001045810-26-000075-index.htm",
        **extras,
    }


def test_quarterly_chart_pivots_members_and_scales_values_but_table_preserves_exact_usd():
    compute = "ComputeAndNetworkingSegmentMember"
    graphics = "GraphicsSegmentMember"
    current = ("2026-04-27", "2026-07-26")
    prior = ("2025-04-28", "2025-07-27")
    rows = [
        _quarterly_row(*current, graphics, 7_922_000_000),
        _quarterly_row(*current, compute, 88_299_000_000),
        _quarterly_row(*prior, graphics, 5_412_000_000),
        _quarterly_row(*prior, compute, 41_331_000_000),
        _quarterly_row("2026-01-26", "2026-04-26", compute, 74_550_000_000),
        _quarterly_row("2026-01-26", current[1], compute, 162_850_000_000),
        _quarterly_row(*current, "DataCenter", 55_000_000_000, axis="ProductOrServiceAxis"),
        _quarterly_row(*current, "EuroSegment", 11_000_000_000, unit="EUR"),
    ]
    output = render_panel({"quarterlySegments": rows}, dataset="quarterlySegments", plot="line")
    chart = output.split("Chart(", 1)[1].split("),", 1)[0]
    compute_label = "Compute & Networking (십억 USD)"
    graphics_label = "Graphics (십억 USD)"
    assert json.loads(f"[{chart}]") == [
        "line", [
            {"periodEnd": prior[1], compute_label: 41.331, graphics_label: 5.412},
            {"periodEnd": "2026-04-26", compute_label: 74.55, graphics_label: None},
            {"periodEnd": current[1], compute_label: 88.299, graphics_label: 7.922},
        ],
        "periodEnd", [compute_label, graphics_label],
    ]
    assert 'Caption("사업부별 분기 매출 · 십억 USD · 분기 종료일 기준")' in output
    assert 'Table(["분기 시작일", "분기 종료일", "사업부", "매출 (USD)", "SEC 공시"]' in output
    for row in rows[:5]:
        assert str(row["value"]) in output
    assert output.count('Link("10-Q · 2026-08-26","https://www.sec.gov/') == 5
    for excluded in (162_850_000_000, 55_000_000_000, 11_000_000_000):
        assert str(excluded) not in output


def test_quarterly_conflicts_remain_in_source_table_without_an_invented_chart_value():
    member = "GraphicsSegmentMember"
    start, end = "2026-04-27", "2026-07-26"
    rows = [
        _quarterly_row(start, end, member, 7_922_000_000),
        _quarterly_row(start, end, member, 7_933_000_000, filingUrl="https://example.com/not-a-sec-filing"),
    ]
    output = render_panel({"quarterlySegments": rows}, dataset="quarterlySegments", plot="bar")
    chart = output.split("Chart(", 1)[1].split("),", 1)[0]
    assert json.loads(f"[{chart}]")[1] == [{"periodEnd": end, "Graphics (십억 USD)": None}]
    assert "7922000000" in output and "7933000000" in output
    assert "서로 다른 관측값" in output and "공시 링크 없음" in output
    assert "example.com" not in output


def test_quarterly_table_only_keeps_raw_values_and_empty_data_displays_explicitly():
    rows = [_quarterly_row("2026-04-27", "2026-07-26", "GraphicsSegmentMember", 7_922_000_000)]
    output = render_panel({"quarterlySegments": rows}, dataset="quarterlySegments", plot="table")
    assert "Chart(" not in output and "7922000000" in output
    no_rows = [{"axis": "ProductOrServiceAxis", "unit": "USD", "value": 0}]
    assert render_panel({"quarterlySegments": no_rows}, dataset="quarterlySegments", plot="line") == (
        'Text("확인된 단일 분기 사업부 매출이 없습니다.")'
    )
