import json

import pytest

from graph.agents.research_canvas_agent.nodes.openui.panels.industry_programs import (
    oil_industry_overview,
    tiger_cub_overview,
)
from graph.agents.research_canvas_agent.nodes.openui.program import (
    append_children,
    presentation_errors,
    reachable_statements,
    render,
    statements,
)
from graph.agents.research_canvas_agent.tools.research.fundsmith_holdings import (
    FUNDSMITH_HOLDINGS,
    FUNDSMITH_INFORMATION_TABLE,
)


@pytest.mark.parametrize("build_stages", [oil_industry_overview, tiger_cub_overview])
def test_every_research_stage_is_reachable_and_uses_only_presentation(build_stages):
    parts = {}
    for children, lines in build_stages():
        delta = statements(append_children(parts, children) + "\n" + "\n".join(lines))
        assert not (set(parts) & set(delta) - {"root"})
        parts.update(delta)
        assert set(reachable_statements(parts, "root")) == set(parts)
        assert presentation_errors(render(parts)) == []


def test_fundsmith_treemap_and_concentration_reconcile_to_edgar():
    holdings = FUNDSMITH_HOLDINGS
    assert len({cusip for _, _, cusip, _ in holdings}) == len(holdings) == 42
    assert sum(value for _, _, _, value in holdings) == 12_922_460_889

    _, disclosures = tiger_cub_overview()[1]
    portfolio = statements("\n".join(disclosures))
    treemap_code = portfolio["fundsmithTreemap"]
    items = json.loads(
        treemap_code[treemap_code.index("[") : treemap_code.rindex("]") + 1]
    )
    assert len(items) == 42
    assert items[0]["label"] == "WAT"
    assert items[0]["value"] == pytest.approx(995_873_920 / 12_922_460_889 * 100)
    assert sum(item["value"] for item in items) == pytest.approx(100)
    assert "995,873,920" in portfolio["fundsmithTopHoldings"]
    assert "54.5%" in portfolio["fundsmithPortfolio"]
    assert "13F에 수익률 미공시" in portfolio["fundsmithPortfolio"]
    assert FUNDSMITH_INFORMATION_TABLE in portfolio["fundsmithPortfolio"]


def test_holdings_answer_preserves_source_dollars_and_ranking_under_changed_values():
    from graph.agents.research_canvas_agent.nodes.openui.panels.industry_programs import holdings_summary

    rows = [('B', 'B Co', 'id-B', 2_000_000_000), ('A', 'A Co', 'id-A', 8_000_000_000)]
    text = holdings_summary(rows, '2025-09-30', '2025-11-15', 'https://www.sec.gov/')
    assert 'USD 10,000,000,000' in text and '| A | 8,000,000,000 | 80.00% |' in text
    assert text.index('| A |') < text.index('| B |')
