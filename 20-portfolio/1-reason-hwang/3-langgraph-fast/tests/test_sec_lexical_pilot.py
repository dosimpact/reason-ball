from types import SimpleNamespace
import json

from langchain_core.messages import ToolMessage

from domains.sec_modeling.lexical_pilot import _query_excerpt, _rule_edges
from graph.primary_graphs.research_canvas_agent.node.deep_research import (
    _MAX_TOOL_RESULT,
    _ResearchTools,
)
from graph.primary_graphs.research_canvas_agent.tools.research.sec_research import _pilot_model_evidence


def test_explicit_first_person_purchase_uses_issuer_identity_and_exact_quote():
    quote = "We purchase memory from SK Hynix Inc., Micron Technology, Inc., and Samsung."
    ticker = "filing:0001045810:0001045810-25-000023"
    aliases = {"micron technology": "cik:0000723125", "samsung": "cik:0001044210"}
    assert _rule_edges({"filingId": ticker, "text": quote}, aliases) == [
        {"source": "cik:0001045810", "target": "cik:0000723125", "relation": "buys_from", "quote": quote},
        {"source": "cik:0001045810", "target": "cik:0001044210", "relation": "buys_from", "quote": quote},
    ]
    assert _rule_edges({"filingId": ticker, "text": "We may purchase from Micron Technology."}, aliases) == []


def test_canvas_model_receives_all_ten_evidence_links_within_preview_limit():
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
    preview = _pilot_model_evidence(payload, "test-generation", "B")
    name = "search_sec_lexical_pilot"
    guard = _ResearchTools({name}, {name}, {name}, lambda message: None, None, lambda: False)
    tool_message = ToolMessage(content=json.dumps(preview), name=name, tool_call_id="test-call")
    request = SimpleNamespace(tool_call={"name": name, "args": {}})
    output = guard._record_evidence(request, tool_message, preview)
    assert len(output.content) <= _MAX_TOOL_RESULT
    rows = json.loads(output.content)["rows"]
    assert [row["evidenceUrl"] for row in rows] == [item["evidenceUrl"] for item in items]
    assert all(row["excerpt"] for row in rows)



def test_query_excerpt_keeps_verbatim_relation_from_late_in_chunk():
    quote = "We depend on water cooling for operating our data center."
    text = "An introductory paragraph. " * 50 + quote + " Some closing context." * 50
    excerpt = _query_excerpt(text, ["water cooling"], [{"quote": quote}])
    assert excerpt in text
    assert len(excerpt) == 560
    assert quote in excerpt
