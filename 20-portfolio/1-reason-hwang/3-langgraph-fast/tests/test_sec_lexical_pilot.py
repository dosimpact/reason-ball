import json
from types import SimpleNamespace

import pytest
from langchain_core.messages import ToolMessage

from domains.sec_modeling.lexical_pilot import _query_excerpt, _rule_edges
from graph.primary_graphs.research_canvas_agent.node.deep_research import (
    _MAX_TOOL_RESULT,
    _ResearchTools,
)
from graph.primary_graphs.research_canvas_agent.tools.research.sec_research import (
    _pilot_model_evidence,
)


def test_explicit_first_person_purchase_uses_issuer_identity_and_exact_quote():
    quote = "We purchase memory from SK Hynix Inc., Micron Technology, Inc., and Samsung."
    ticker = "filing:0001045810:0001045810-25-000023"
    aliases = {"micron technology": "cik:0000723125", "samsung": "cik:0001044210"}
    assert _rule_edges({"filingId": ticker, "text": quote}, aliases) == [
        {"source": "cik:0001045810", "target": "cik:0000723125", "relation": "buys_from", "quote": quote},
        {"source": "cik:0001045810", "target": "cik:0001044210", "relation": "buys_from", "quote": quote},
    ]
    assert _rule_edges({"filingId": ticker, "text": "We may purchase from Micron Technology."}, aliases) == []


@pytest.mark.parametrize("use_filing_context", (False, True))
def test_canvas_model_receives_all_ten_evidence_links_within_preview_limit(use_filing_context):
    items = [{
        "ticker": "AAA", "filingId": f"filing:{index}", "form": "10-K",
        "filingDate": "2025-07-30", "itemCode": "1A", "text": "Excerpt. " * 500,
        "sourceUrl": "https://www.sec.gov/Archives/foo",
        "evidenceUrl": f"/api/fastapi-langgraph/research-canvas/data/sec-pilot-evidence?evidenceId={index}",
        "paths": [
            {"direction": "undirected", "entity": "resource:cooling",
             "seedFilingId": "filing:0", "seedSourceUrl": "https://www.sec.gov/Archives/bar"},
            {"direction": "directed", "source": "cik:0000000001", "target": "resource:cooling",
             "relation": "uses", "quote": "Direct evidence. " * 100},
        ],
    } for index in range(10)]
    payload = {"items": items, "trace": {"seeds": [], "rankedEvidenceIds": [], "counts": {}}}
    preview = _pilot_model_evidence(
        payload, "test-generation", "B", use_filing_context=use_filing_context
    )
    name = "search_sec_lexical_pilot"
    guard = _ResearchTools({name}, {name}, {name}, lambda message: None, None, lambda: False)
    tool_message = ToolMessage(content=json.dumps(preview), name=name, tool_call_id="test-call")
    request = SimpleNamespace(tool_call={"name": name, "args": {}})
    output = guard._record_evidence(request, tool_message, preview)
    assert len(output.content) <= _MAX_TOOL_RESULT
    content = json.loads(output.content)
    rows = content["rows"]
    assert "filingSynthesis" not in content
    if use_filing_context:
        assert len(guard.pilot_filing_synthesis) == 8
        assert guard.pilot_filing_synthesis[0]["filingId"] == "filing:0"
        assert len(guard.pilot_filing_synthesis[0]["excerpt"]) > len(rows[0]["excerpt"])
    else:
        assert guard.pilot_filing_synthesis is None
    assert [row["evidenceUrl"] for row in rows] == [item["evidenceUrl"] for item in items]
    assert all(row["excerpt"] for row in rows)



def test_query_excerpt_keeps_verbatim_relation_from_late_in_chunk():
    quote = "We depend on water cooling for operating our data center."
    text = "An introductory paragraph. " * 50 + quote + " Some closing context." * 50
    excerpt = _query_excerpt(text, ["water cooling"], [{"quote": quote}])
    assert excerpt in text
    assert len(excerpt) == 560
    assert quote in excerpt


@pytest.mark.asyncio
async def test_pilot_research_uses_one_read_and_one_synthesis_and_builds_a_cited_table():
    from langchain_core.messages import AIMessage
    from langchain_core.tools import tool

    from graph.primary_graphs.research_canvas_agent.node.deep_research import (
        _run_pilot_research,
    )
    from graph.primary_graphs.research_canvas_agent.node.openui.program import (
        statements,
    )
    from graph.primary_graphs.research_canvas_agent.node.turn_execution import (
        _sec_pilot_table_patch,
    )

    calls = []

    @tool
    async def search_sec_lexical_pilot(query: str, asOf: str, forms: list[str]) -> dict:
        """Fixture pilot reader."""
        calls.append((query, asOf, forms))
        return {
            "status": "ready", "source": "SEC EDGAR", "rows": [{
                "ticker": "NVDA", "filingId": "test-filing", "form": "10-K",
                "filingDate": "2025-02-15", "itemCode": "1A",
                "sourceUrl": "https://www.sec.gov/Archives/source",
                "evidenceUrl": "/api/fastapi-langgraph/research-canvas/data/sec-pilot-evidence?generationId=demo&evidenceId=sec-pilot%3Ademo%3Aitem",
                "excerpt": "The site uses liquid cooling.", "paths": [],
            }],
        }

    class SummaryModel:
        async def ainvoke(self, messages):
            calls.append(json.loads(messages[-1].content))
            return AIMessage(content="공시에서 액체 냉각 설비를 확인했습니다.")

    name = search_sec_lexical_pilot.name
    guard = _ResearchTools({name}, {name}, {name}, lambda message: None, None, lambda: False)
    question = "2025-02-28 기준 10-K에서 냉각 자료를 찾아줘"
    answer = await _run_pilot_research(
        SummaryModel(), search_sec_lexical_pilot, guard,
        {"question": question, "today": "2026-12-05"},
    )
    assert answer.text
    assert calls[0] == (question, "2025-02-28", ["10-K"])
    assert len(calls) == 2 and len(calls[1]["evidence"]) == 1
    assert guard.reads == 1
    patch = _sec_pilot_table_patch(
        {"program": 'root = Col([secPilotEvidence1],3)\nsecPilotEvidence1 = Text("Existing")'},
        guard.observations,
    )
    parts = statements(patch["program"])
    assert "secPilotEvidence1" in parts["root"]
    assert "secPilotEvidence2" in parts["root"]
    assert 'Link("공시 발췌문",' in parts["secPilotEvidence2"]
    assert "The site uses liquid cooling." in parts["secPilotEvidence2"]
    assert "secPilotEvidence1" in statements(_sec_pilot_table_patch({"program": ""}, guard.observations)["program"])["root"]


def test_pilot_starter_availability_requires_nonempty_published_generation(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from domains.sec_modeling import store
    from server.research_canvas.router import router

    manifest = []
    opened = []

    class FixtureStore:
        def __init__(self):
            opened.append(True)

        def records(self, generation, kind):
            assert generation == "sec-pilot:ready"
            assert kind == "PilotManifest"
            return manifest

        def close(self):
            pass

    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)
    monkeypatch.setattr(store, "GraphStore", FixtureStore)
    monkeypatch.delenv("SEC_LEXICAL_PILOT_GENERATION", raising=False)
    route = "/sec-pilot-availability"
    assert client.get(route).json() == {"available": False}
    assert not opened

    monkeypatch.setenv("SEC_LEXICAL_PILOT_GENERATION", "ready")
    monkeypatch.setenv("SEC_LEXICAL_PILOT_MODE", "C")
    assert client.get(route).json() == {"available": False}
    manifest.append({"chunks": 14, "structured": False})
    assert client.get(route).json() == {"available": False}
    manifest[0]["structured"] = True
    response = client.get(route)
    assert response.json() == {"available": True}
    assert response.headers["Cache-Control"] == "no-store"


def test_donor_snapshot_replaces_exact_filing_only(monkeypatch):
    from domains.sec_modeling import lexical_pilot

    donor_stats = {"chunks": 1, "structuredSelected": 0}
    donor_manifest = {
        "filingIds": ["replace"], "byFiling": {"replace": donor_stats},
        "rulePolicy": "direction-v2", "aliases": {"hbm": "product:hbm"},
        "structured": False,
    }
    store = SimpleNamespace(records=lambda generation, kind: [donor_manifest])
    old = {"data": json.dumps({"filingId": "replace", "vectorId": "old"})}
    untouched = {"data": json.dumps({"filingId": "keep", "vectorId": "shared"})}
    incoming = {"data": json.dumps({"filingId": "replace", "vectorId": "donor"})}
    monkeypatch.setattr(lexical_pilot, "_snapshot_rows", lambda store, generation, filing, with_text: [incoming])
    base = {
        "filingIds": ["keep", "replace"],
        "byFiling": {"keep": {"chunks": 1, "structuredSelected": 1}, "replace": {"chunks": 1}},
        "aliases": {"high bandwidth memory": "product:hbm"}, "rulePolicy": "direction-v2",
        "structured": True,
    }
    rows = lexical_pilot._include_filing(store, base, [untouched, old], "source", "replace")
    assert rows == [untouched, incoming]
    assert base["includedFiling"] == {"filingId": "replace", "donor": "source", "replaced": True}
    assert base["aliases"]["hbm"] == "product:hbm"
    assert base["selectedChunks"] == 1
    assert base["structured"] is False
