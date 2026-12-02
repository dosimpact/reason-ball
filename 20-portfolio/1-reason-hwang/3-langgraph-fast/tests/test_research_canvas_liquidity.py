from datetime import date

from domains.research_canvas import liquidity
from graph.primary_graphs.research_canvas_agent.node.openui.panels.liquidity_program import (
    liquidity_stages,
)
from graph.primary_graphs.research_canvas_agent.node.openui.program import statements


def test_net_liquidity_uses_same_dates_units_and_signed_weekly_changes():
    first, second, gap = (date(2026, 10, day) for day in (7, 14, 28))
    assets = {
        first: 6_700_000,
        second: 6_690_000,
        date(2026, 10, 21): 6_700_000,
        gap: 6_700_000,
    }
    treasury = {first: 800_000, second: 780_000, gap: 900_000}
    overnight = {first: 1.1, second: 1.3, gap: 1.6}
    levels, changes = liquidity.net_liquidity(assets, treasury, overnight)
    assert [row["date"] for row in levels] == [
        first.isoformat(),
        second.isoformat(),
        gap.isoformat(),
    ]
    assert levels[0]["순유동성"] == 5_898.9
    assert changes == [
        {
            "date": second.isoformat(),
            "Fed": -10,
            "TGA": 20,
            "RRP": -0.2,
            "순유동성 변화": 9.8,
        }
    ]
    assert liquidity.change(levels, "순유동성", 1, max_lag=0) is None


def test_aligns_etf_and_policy_observations_without_lookahead():
    first, second, third = (date(2026, 10, day) for day in (7, 8, 9))
    assert liquidity.ratio(
        {first: 80, second: 84}, {second: 100, third: 90}, "ETF"
    ) == [
        {"date": second.isoformat(), "ETF": 0.84},
    ]
    rows = liquidity.policy_gap(
        {first: 4, second: 4, third: 4},
        {first: 3.75, second: 3.75, third: 3.75},
        {second: 2.75, third: 3},
    )
    assert [row["한미 금리차"] for row in rows] == [112.5, 87.5]


def test_nfci_uses_published_decomposition_on_the_observation_date(monkeypatch):
    raw = (
        "Friday_of_Week,NFCI,Risk,Credit,Leverage\n"
        "2026/10/09,-0.48,-0.23,-0.15,-0.10\n"
        "2026/10/16,-0.47,-0.20,-0.16,-0.11\n"
    )
    monkeypatch.setattr(liquidity, "read_source", lambda url, **kwargs: raw)
    assert liquidity._nfci(date(2026, 10, 10)) == [
        {
            "date": "2026-10-09",
            "NFCI": -0.48,
            "Risk": -0.23,
            "Credit": -0.15,
            "Leverage": -0.1,
        },
    ]


def test_dashboard_keeps_validly_scoped_empty_sections_on_source_failure():
    stages = liquidity_stages({}, date(2026, 11, 25))
    children = [child for stage, _ in stages for child in stage]
    program = f"root = Col([{','.join(children)}],3)\n" + "\n".join(
        line for _, declarations in stages for line in declarations
    )
    indexed = statements(program)
    assert all(child in indexed for child in children)
    assert len(indexed) == 24
    assert "자료 없음" in indexed["policyLiquidity"]
    assert "https://data.bis.org" in indexed["bisTrend"]


def test_net_liquidity_uses_prior_day_rrp_on_unreported_wednesday():
    wednesday = date(2026, 11, 11)
    levels, _ = liquidity.net_liquidity(
        {wednesday: 6_758_867},
        {wednesday: 912_134},
        {date(2026, 11, 10): 0.152, date(2026, 11, 12): 0.25},
    )
    assert levels[0]["rrpDate"] == "2026-11-10"
    assert levels[0]["순유동성"] == 5_846.581


def test_legacy_chart_uses_signed_bars_and_a_separate_total_line():
    first, second = date(2026, 10, 7), date(2026, 10, 14)
    sources = {
        "WALCL": {first: 6_700_000, second: 6_690_000},
        "WDTGAL": {first: 800_000, second: 780_000},
        "RRPONTSYD": {first: 1.1, second: 1.3},
        "nfci": [
            {
                "date": "2026-10-09",
                "NFCI": -0.48,
                "Risk": -0.23,
                "Credit": -0.15,
                "Leverage": -0.1,
            },
        ],
    }

    def declarations(extended_charts):
        stages = liquidity_stages(sources, second, extended_charts=extended_charts)
        return statements("\n".join(line for _, lines in stages for line in lines))

    legacy = declarations(False)
    modern = declarations(True)

    assert '["Fed", "TGA", "RRP"],"number",null,false,270)' in legacy["netContributions"]
    assert '["순유동성 변화"],"number",null,false,170)' in legacy["netContributions"]
    assert '"Fed": -10.0' in legacy["netContributions"]
    assert '"RRP": -0.2' in legacy["netContributions"]
    assert '["Risk", "Credit", "Leverage"],"number",null,false,315)' in legacy["nfciPanel"]
    assert '["NFCI"],"number",null,false,170)' in legacy["nfciPanel"]
    assert 'null,true,270,["순유동성 변화"],false)' in modern["netContributions"]
    assert 'null,true,315,["NFCI"],false)' in modern["nfciPanel"]
    assert "null,false,270)" in legacy["fedNet"]
    assert "null,false,270,[],true)" in modern["fedNet"]
