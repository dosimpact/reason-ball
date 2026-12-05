import pytest

from graph.primary_graphs.research_canvas_agent.node.deep_research import research_brief
from graph.primary_graphs.research_canvas_agent.tools.research import sec_research
from tests.fixtures.research_canvas_sec_tools_app import (
    FILING_IDS,
    QUESTION,
    SCOPED_ISSUERS,
    SecFixtureModel,
    sec_client,
)


@pytest.mark.asyncio
async def test_sec_tools_preserve_two_issuer_provenance_without_recording_invalid_facts(
    monkeypatch,
):
    trace = []
    monkeypatch.setattr(
        sec_research, "SecBffClient", lambda **kwargs: sec_client(trace)
    )
    model = SecFixtureModel()

    async def unexpected_read(query):
        pytest.fail(f"Unexpected non-SEC lookup: {query!r}")

    result = await research_brief(
        model, QUESTION, "AAPL", unexpected_read, lambda _: None, canvas={}
    )

    assert result.completed
    assert {
        "search_sec_evidence",
        "query_sec_xbrl_facts",
        "get_sec_evidence",
        "get_sec_modeling_results",
        "get_sec_filing_content",
    } == {item["tool"] for item in result.observations.values()}
    rows_by_tool = {
        item["tool"]: item["payload"]["rows"] for item in result.observations.values()
    }
    assert {row["filingId"] for row in rows_by_tool["search_sec_evidence"]} == set(
        SCOPED_ISSUERS
    )
    (fact,) = rows_by_tool["query_sec_xbrl_facts"]
    (evidence,) = rows_by_tool["get_sec_evidence"]
    assert fact["filingId"] == evidence["filingId"] == FILING_IDS["AAPL"]
    assert fact["normalizedValue"] == "100"
    assert fact["endDate"] == "2025-09-27"
    assert "displayHtml" not in evidence
    for blocked in ("unknown-filing", "unknown-detail", "ambiguous-detail"):
        assert "observationId" not in model.completed[blocked]
    assert [path for _, path, _ in trace if path.startswith("modeling/evidence/")] == [
        "modeling/evidence/ev-AAPL"
    ]


def test_graph_comparison_planner_and_renderer_keep_sources_for_each_issuer():
    from graph.primary_graphs.research_canvas_agent.node.planning import _view_errors
    from graph.primary_graphs.research_canvas_agent.node.turn_execution import _sec_graph_render_context
    from graph.primary_graphs.research_canvas_agent.schemas import PanelPlan, Plan

    observations = {}
    for ticker, filing_id in FILING_IDS.items():
        _, cik, accession = filing_id.split(":")
        url = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession.replace('-', '')}/{accession}-index.htm"
        observations[ticker] = {"tool": "get_sec_evidence", "payload": {
            "evidenceKind": "sec_filing_graph",
            "rows": [{"filingId": filing_id, "ticker": ticker, "sourceUrl": url,
                      "supportingChunks": [{"text": f"{ticker} relies on a supplier."}]}],
            "sources": [{"id": filing_id, "url": url}],
        }}
    panel = PanelPlan(title="공급업체 비교", type="observation", plot="table", observation_ids=list(observations))
    assert _view_errors(Plan(panels=[panel]), observations) == []
    context = _sec_graph_render_context(observations)["secFilingEvidence"]
    for ticker, item in context.items():
        row, = item["rows"]
        assert row["sourceUrl"] == item["sources"][0]["url"]
        assert row["supportingExcerpts"] == [f"{ticker} relies on a supplier."]
    assert _view_errors(Plan(panels=[panel]), {"AAPL": observations["AAPL"]})
