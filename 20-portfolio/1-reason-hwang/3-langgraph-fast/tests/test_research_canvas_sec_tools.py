import json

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


async def unexpected_read(query):
    pytest.fail(f"Unexpected non-SEC lookup: {query!r}")


@pytest.mark.parametrize("path, valid", [
    ("https://www.sec.gov/Archives/edgar/data/797564/000079756425000003/page-13.JPG", True),
    ("https://www.sec.gov/Archives/edgar/data/797564/000079756425000004/page-13.jpg", False),
    ("https://www.sec.gov.example.com/Archives/edgar/data/797564/000079756425000003/page-13.jpg", False),
    ("https://www.sec.gov/Archives/edgar/data/797564/000079756425000003/../page-13.jpg", False),
])
def test_canvas_ocr_detail_preserves_only_the_scoped_sec_scan_page(path, valid):
    detail = sec_research._processed_detail({
        "filingId": "filing:0000797564:0000797564-25-000003", "itemCode": "PAGE-013",
        "text": "Opinion on the financial statements", "textOrigin": "ocr",
        "sourceImageUrl": path, "sourceImageSha256": "a" * 64,
    })
    assert detail["itemCode"] == "PAGE-013"
    assert (detail.get("sourceImageUrl") == path) is valid
    assert (detail.get("textOrigin") == "ocr") is valid


@pytest.mark.asyncio
async def test_sec_tools_preserve_two_issuer_provenance_without_recording_invalid_facts(
    monkeypatch,
):
    trace = []
    monkeypatch.setattr(
        sec_research, "SecBffClient", lambda **kwargs: sec_client(trace)
    )
    model = SecFixtureModel()

    result = await research_brief(
        model, QUESTION, "AAPL", unexpected_read, lambda _: None, canvas={}
    )

    assert result.completed
    assert {
        "graph_search_evidence_sec",
        "graph_query_xbrl_facts_sec",
        "get_sec_filing_content",
    } == {item["tool"] for item in result.observations.values()}
    rows_by_tool = {
        item["tool"]: item["payload"]["rows"] for item in result.observations.values()
    }
    assert {row["filingId"] for row in rows_by_tool["graph_search_evidence_sec"]} == set(
        SCOPED_ISSUERS
    )
    (fact,) = rows_by_tool["graph_query_xbrl_facts_sec"]
    assert fact["filingId"] == FILING_IDS["AAPL"]
    assert fact["normalizedValue"] == "100"
    assert fact["endDate"] == "2025-09-27"
    for evidence in rows_by_tool["graph_search_evidence_sec"]:
        assert evidence["supportingChunks"][0]["text"] == f"{evidence['ticker']} verified source paragraph."
    assert "observationId" not in model.completed["unknown-filing"]
    assert sorted(path for _, path, _ in trace if path.startswith("modeling/evidence/")) == [
        "modeling/evidence/ev-AAPL", "modeling/evidence/ev-NVDA",
    ]


@pytest.mark.asyncio
async def test_canvas_sec_tool_surface_issuer_disambiguation_and_empty_graph_status(monkeypatch):
    trace = []
    monkeypatch.setattr(sec_research, "SecBffClient", lambda **kwargs: sec_client(trace))
    tools, _ = sec_research.build_canvas_sec_tools()
    by_name = {tool.name: tool for tool in tools}
    assert set(by_name) == {
        "list_sec_filings", "get_sec_filing_content",
        "graph_search_evidence_sec", "graph_query_xbrl_facts_sec",
    }
    listing = by_name["list_sec_filings"]
    ambiguous = await listing.ainvoke({"companyName": "Both"})
    assert ambiguous["status"] == "ambiguous"
    assert {row["ticker"] for row in ambiguous["candidates"]} == {"AAPL", "NVDA"}
    assert (await listing.ainvoke({"companyName": "Unknown"}))["status"] == "no_data"
    assert all(path == "companies" for _, path, _ in trace)
    assert (await listing.ainvoke({"companyName": "Apple", "ticker": "NVDA"}))["status"] == "no_data"
    former = await listing.ainvoke({"cik": FILING_IDS["AAPL"].split(":")[1], "includeFormerRegistrants": True})
    assert "filing:0000000042:0000000042-25-000001" in {row["filingId"] for row in former["items"]}
    for company in ("Apple", "NVIDIA"):
        assert (await listing.ainvoke({"companyName": company}))["status"] == "ready"
    foreign = await by_name["graph_search_evidence_sec"].ainvoke(
        {"filingIds": SCOPED_ISSUERS, "query": "foreign-detail"}
    )
    assert "FOREIGN DISCLOSURE" not in str(foreign)
    empty = await by_name["graph_search_evidence_sec"].ainvoke(
        {"filingIds": SCOPED_ISSUERS, "query": "missing"}
    )
    assert empty["status"] == "no_data"
    assert {row["filingId"]: row["publicationStatus"] for row in empty["modeling"]} == {
        FILING_IDS["AAPL"]: "published", FILING_IDS["NVDA"]: "unpublished",
    }


@pytest.mark.asyncio
async def test_canvas_cites_model1_and_reports_its_coverage_when_model2_is_stale(monkeypatch):
    monkeypatch.setattr(sec_research, "SecBffClient", lambda **kwargs: sec_client([], model1_searchable=True))
    tools, _ = sec_research.build_canvas_sec_tools()
    by_name = {tool.name: tool for tool in tools}
    for filing_id in SCOPED_ISSUERS:
        cik = filing_id.split(":")[1]
        assert (await by_name["list_sec_filings"].ainvoke({"cik": cik}))["status"] == "ready"
    search = by_name["graph_search_evidence_sec"]
    hits = await search.ainvoke({"filingIds": SCOPED_ISSUERS, "query": "sales"})
    nvidia = next(row for row in hits["rows"] if row["filingId"] == FILING_IDS["NVDA"])
    assert nvidia["generationId"] == "structure"
    assert nvidia["type"] == "Chunk"
    assert nvidia["citationStatus"] == "verified"
    empty = await search.ainvoke({"filingIds": SCOPED_ISSUERS, "query": "missing"})
    assert empty["modeling"] == [
        {"filingId": FILING_IDS["AAPL"], "stage": 2, "publicationStatus": "published"},
        {"filingId": FILING_IDS["NVDA"], "stage": 1, "publicationStatus": "published"},
    ]


@pytest.mark.asyncio
async def test_large_sec_tool_message_preserves_per_issuer_citations_and_full_observation(monkeypatch):
    from graph.primary_graphs.research_canvas_agent.node.deep_research import _MAX_TOOL_RESULT

    monkeypatch.setattr(sec_research, "SecBffClient", lambda **kwargs: sec_client([], long_excerpts=True))
    model = SecFixtureModel()

    result = await research_brief(model, QUESTION, "AAPL", unexpected_read, lambda _: None, canvas={})
    assert result.completed
    preview = model.completed["search"]
    full = result.observations[preview["observationId"]]["payload"]
    assert len(json.dumps(full, ensure_ascii=False)) > _MAX_TOOL_RESULT
    assert len(json.dumps(preview, ensure_ascii=False)) <= _MAX_TOOL_RESULT
    assert len(preview["rows"]) == len(full["rows"]) == 2
    for row, original in zip(preview["rows"], full["rows"], strict=True):
        assert row["ticker"] == original["ticker"]
        assert row["filingId"] == original["filingId"] == FILING_IDS[row["ticker"]]
        assert row["sourceUrl"] == original["sourceUrl"]
        assert row["supportingText"].startswith(f"{row['ticker']} verified source paragraph.")
        assert original["supportingChunks"][0]["text"].startswith(row["supportingText"])
        assert len(original["supportingChunks"][0]["text"]) > len(row["supportingText"])


def test_graph_comparison_planner_and_renderer_keep_sources_for_each_issuer():
    from graph.primary_graphs.research_canvas_agent.node.planning import _view_errors
    from graph.primary_graphs.research_canvas_agent.node.turn_execution import _sec_graph_render_context
    from graph.primary_graphs.research_canvas_agent.schemas import PanelPlan, Plan

    observations = {}
    for ticker, filing_id in FILING_IDS.items():
        _, cik, accession = filing_id.split(":")
        url = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession.replace('-', '')}/{accession}-index.htm"
        observations[ticker] = {"tool": "graph_search_evidence_sec", "payload": {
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


class GraphToolSequence:
    def __init__(self, calls=()):
        self.calls = iter(calls)
        self.names = set()
        self.results = {}

    def bind_tools(self, tools, **kwargs):
        self.names = {tool.name for tool in tools}
        return self

    async def ainvoke(self, messages, **kwargs):
        from langchain_core.messages import AIMessage, ToolMessage

        self.results = {message.tool_call_id: json.loads(message.content) for message in messages
                        if isinstance(message, ToolMessage)}
        call = next(self.calls, None)
        if not call:
            return AIMessage(content="조회 결과를 확인했습니다.")
        name, args, identity = call
        return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": identity}])


@pytest.mark.asyncio
@pytest.mark.parametrize(("question", "only_shared"), [
    ("NVDA의 10-K 그래프에서 고객사를 찾아줘. 원문도 확인해줘.", True),
    ("AAPL의 XBRL 수치를 표로 비교해줘.", True),
    ("AAPL 10-K 원문 보고서를 요약하고 XBRL 수치도 함께 비교해줘.", False),
    ("AAPL의 10-K 매출 그래프를 그려줘.", False),
    ("NVDA의 공시가 없으면 수집한 후 재조회해줘.", False),
])
async def test_actual_agent_bound_sec_tools_for_graph_and_mixed_tasks(question, only_shared):
    model = GraphToolSequence()
    await research_brief(model, question, None, unexpected_read, lambda _: None, canvas={})
    assert {"list_sec_filings", "get_sec_filing_content", "graph_search_evidence_sec",
            "graph_query_xbrl_facts_sec", "collect_missing_sec_filings"} <= model.names
    legacy = {"read_filing_report", "read_company_filings", "fundsmith_filing"}
    assert (model.names & legacy) == (set() if only_shared else legacy)


@pytest.mark.asyncio
async def test_graph_collection_requires_exact_missing_list_and_replays_period(monkeypatch):
    import httpx
    from domains.sec_tools.tools import SecBffClient
    from graph.primary_graphs.research_canvas_agent.tools.research import filing_collection

    writes = []
    edits = []
    start = "2026-01-01"
    filters = {"ticker": "NVDA", "formType": "10-K", "since": start}

    def respond(request):
        assert request.url.path.endswith("/filings")
        assert request.url.params["ticker"] == "NVDA"
        return httpx.Response(200, json={"items": [], "pagination": {"totalItems": 0}})

    async def collect(ticker, **kwargs):
        writes.append((ticker, kwargs))
        return {"status": "collected"}

    async def stage(operations, observations):
        edits.append(operations)
        return {"status": "staged"}

    monkeypatch.setattr(sec_research, "SecBffClient", lambda **kw: SecBffClient(
        base_url="http://fixture-bff", transport=httpx.MockTransport(respond)
    ))
    monkeypatch.setattr(filing_collection, "collect_missing_sec_filings", collect)
    collect_name = "collect_missing_sec_filings"
    edit_args = {"operations": [{"kind": "delete", "blockIds": ["old"]}]}
    model = GraphToolSequence([
        ("list_sec_filings", {**filters, "page": 2}, "page-two"),
        (collect_name, {"ticker": "NVDA"}, "page-only"),
        ("list_sec_filings", {**filters, "status": "failed"}, "filtered"),
        (collect_name, {"ticker": "NVDA"}, "status-only"),
        ("list_sec_filings", filters, "eligible"),
        (collect_name, {"ticker": "NVDA", "report_date": "2025-01-01"}, "mismatch"),
        (collect_name, {"ticker": "NVDA"}, "collect"),
        ("list_sec_filings", {**filters, "formType": "10-Q"}, "wrong-replay"),
        ("edit_canvas", edit_args, "blocked-edit"),
        ("list_sec_filings", filters, "replay"),
        ("edit_canvas", edit_args, "allowed-edit"),
    ])
    await research_brief(model, "NVDA의 10-K 그래프에서 2026년 이후 공시를 찾아줘.", None,
                         unexpected_read, lambda _: None, canvas={}, stage_canvas_edit=stage)
    assert writes == [("NVDA", {"report_date": start, "year": None})]
    assert model.results["page-only"]["reason"] == model.results["status-only"]["reason"] == "prerequisite_missing"
    assert model.results["mismatch"]["reason"] == "period_mismatch"
    assert model.results["blocked-edit"]["code"] == "filing_reread_required"
    assert model.results["allowed-edit"]["status"] == "staged"
    assert len(edits) == 1


@pytest.mark.asyncio
async def test_ambiguous_issuer_and_empty_graph_stage_cannot_authorize_collection(monkeypatch):
    from graph.primary_graphs.research_canvas_agent.tools.research import filing_collection

    monkeypatch.setattr(sec_research, "SecBffClient", lambda **kwargs: sec_client([]))

    async def unexpected_collection(*args, **kwargs):
        pytest.fail("Stored filings and ambiguous issuers must not start collection")

    monkeypatch.setattr(filing_collection, "collect_missing_sec_filings", unexpected_collection)
    collect = "collect_missing_sec_filings"
    model = GraphToolSequence([
        ("list_sec_filings", {"companyName": "Both", "formType": "10-K"}, "ambiguous"),
        (collect, {"ticker": "NVDA"}, "ambiguous-collect"),
        ("list_sec_filings", {"companyName": "Apple", "formType": "10-K"}, "apple"),
        ("list_sec_filings", {"companyName": "NVIDIA", "formType": "10-K"}, "nvidia"),
        ("graph_search_evidence_sec", {"filingIds": SCOPED_ISSUERS, "query": "missing"}, "empty-stage"),
        (collect, {"ticker": "NVDA"}, "stage-collect"),
    ])
    await research_brief(model, "AAPL과 NVDA의 10-K 그래프에서 고객사를 비교해줘.", None,
                         unexpected_read, lambda _: None, canvas={})
    assert model.results["ambiguous"]["status"] == "ambiguous"
    assert model.results["empty-stage"]["status"] == "no_data"
    assert model.results["ambiguous-collect"]["reason"] == model.results["stage-collect"]["reason"] == "prerequisite_missing"
