"""Run the real canvas graph against a scripted model and two SEC issuers."""

import json

import httpx
from langchain_core.messages import AIMessage, ToolMessage

from domains.sec_tools.tools import SecBffClient

ISSUERS = {
    "AAPL": ("0000320193", "0000320193-25-000079"),
    "NVDA": ("0001045810", "0001045810-25-000023"),
}
FILING_IDS = {
    ticker: f"filing:{cik}:{accession}" for ticker, (cik, accession) in ISSUERS.items()
}
SCOPED_ISSUERS = list(FILING_IDS.values())
SEC_TOOLS = {
    "list_sec_filings",
    "get_sec_filing_content",
    "graph_search_evidence_sec",
    "graph_query_xbrl_facts_sec",
}
QUESTION = "AAPL과 NVDA의 SEC 10-K 그래프에서 공시 매출을 비교해 채팅에 알려 줘."


def _call(name, args, call_id):
    return {"name": name, "args": args, "id": call_id}


class SecFixtureModel:
    """Exercise each capability using separate model turns for provenance checks."""

    def bind_tools(self, tools, **kwargs):
        registered = {tool.name for tool in tools}
        assert SEC_TOOLS <= registered
        assert not {"fundsmith_filing", "read_company_filings", "read_filing_report"} & registered
        assert not {"search_sec_companies", "graph_get_evidence_sec",
                    "graph_get_modeling_status_sec", "graph_get_modeling_results_sec"} & registered
        assert (
            not {
                "sync_all_sec_company_filings",
                "sync_sec_company_filings",
                "sync_sec_companies",
            }
            & registered
        )
        return self

    async def ainvoke(self, messages, **kwargs):
        completed = {
            message.tool_call_id: json.loads(message.content)
            for message in messages
            if isinstance(message, ToolMessage)
        }
        calls = []
        if "list-AAPL" not in completed:
            calls = [
                _call("list_sec_filings", {"companyName": company, "formType": "10-K"}, f"list-{ticker}")
                for ticker, company in (("AAPL", "Apple"), ("NVDA", "NVIDIA"))
            ]
        elif "search" not in completed:
            cik, accession = ISSUERS["AAPL"]
            calls = [
                _call(
                    "get_sec_filing_content",
                    {"cik": cik, "accessionNo": accession, "query": "Net sales"},
                    "original",
                ),
                _call(
                    "graph_search_evidence_sec",
                    {"filingIds": SCOPED_ISSUERS, "query": "sales"},
                    "search",
                ),
                _call("graph_query_xbrl_facts_sec", {"filingIds": SCOPED_ISSUERS}, "facts"),
            ]
        elif "unknown-filing" not in completed:
            calls = [
                _call(
                    "graph_query_xbrl_facts_sec",
                    {
                        "filingIds": [
                            FILING_IDS["AAPL"],
                            "filing:0000000042:0000000042-25-000001",
                        ]
                    },
                    "unknown-filing",
                ),
            ]
        self.completed = completed
        if calls:
            return AIMessage(content="", tool_calls=calls)
        return AIMessage(content="AAPL과 NVDA의 보고 기간과 단위를 검토했습니다.")


def sec_client(trace, *, long_excerpts=False, model1_searchable=False):
    def respond(request):
        path = request.url.path.removeprefix("/api/sec/")
        body = json.loads(request.content) if request.content else None
        trace.append((request.method, path, body))
        if path == "companies":
            names = {"AAPL": "Apple", "NVDA": "NVIDIA"}
            query = request.url.params.get("q", "")
            companies = [
                {"ticker": ticker, "cik": ISSUERS[ticker][0], "name": name}
                for ticker, name in names.items()
                if query in (name, "Both") or request.url.params.get("ticker") == ticker
            ]
            return httpx.Response(200, json={"items": companies, "total": len(companies)})
        if path == "filings":
            cik = request.url.params["cik"]
            ticker = next(
                ticker for ticker, (issuer, _) in ISSUERS.items() if issuer == cik
            )
            accession = ISSUERS[ticker][1]
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "cik": cik,
                            "accessionNo": accession,
                            "formType": "10-K",
                            "reportDate": "2025-09-27"
                            if ticker == "AAPL"
                            else "2025-01-26",
                            "filingDate": "2025-10-31"
                            if ticker == "AAPL"
                            else "2025-02-26",
                            "status": "downloaded",
                            "filingUrl": f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession.replace('-', '')}/filing.htm",
                        },
                        {"cik": "0000000042", "accessionNo": "0000000042-25-000001"},
                    ],
                    "total": 2,
                },
            )
        if path.endswith("/content"):
            return httpx.Response(
                200,
                text="<html><p>Net sales were 100 USD in the reporting period.</p></html>",
            )
        if path.endswith("/status"):
            stages = {"1": {"generationId": "structure"}}
            if ISSUERS["AAPL"][0] in path:
                stages["2"] = {"generationId": "published", "inputGenerationId": "structure"}
            elif model1_searchable:
                stages["1"]["searchableChunks"] = 2
                stages["2"] = {"generationId": "obsolete", "inputGenerationId": "replaced"}
            return httpx.Response(200, json={"stages": stages})
        if path == "modeling/search":
            assert body["filingIds"] == SCOPED_ISSUERS
            if body["query"] == "missing":
                return httpx.Response(200, json={"items": []})
            if body["query"] == "foreign-detail":
                rows = [
                    {**_source(ticker), "id": f"wrong-{ticker}", "evidenceId": f"wrong-{ticker}"}
                    for ticker in ISSUERS
                ]
            else:
                rows = [_source(ticker) for ticker in ISSUERS]
                if model1_searchable:
                    rows[1].update(generationId="structure", type="Chunk")
            return httpx.Response(200, json={"items": rows})
        if path == "modeling/facts/query":
            assert body["filingIds"] == SCOPED_ISSUERS
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            **_source("AAPL"),
                            "id": "fact-AAPL",
                            "conceptQName": "us-gaap:Revenue",
                            "evidenceIds": ["ev-AAPL"],
                            "normalizedValue": "100",
                            "valueType": "numeric",
                            "unit": {"numerator": ["USD"], "denominator": []},
                            "context": {
                                "startDate": "2024-09-29",
                                "endDate": "2025-09-27",
                            },
                        },
                        {
                            **_source("NVDA"),
                            "id": "inactive-NVDA",
                            "isActive": False,
                            "normalizedValue": "500",
                        },
                        # Simulate a corrupt upstream result for the second issuer.
                        {
                            **_source("NVDA"),
                            "filingId": "filing:0000000042:0000000042-25-000001",
                            "id": "fact-other",
                            "normalizedValue": "999",
                        },
                    ]
                },
            )
        if path in {"modeling/evidence/wrong-AAPL", "modeling/evidence/wrong-NVDA"}:
            evidence_id = path.rsplit("/", 1)[-1]
            source = {**_source("NVDA"), "id": evidence_id, "text": "FOREIGN DISCLOSURE"}
            if evidence_id == "wrong-NVDA":
                source["generationId"] = "obsolete"
            return httpx.Response(200, json=source)
        if path in {"modeling/evidence/ev-AAPL", "modeling/evidence/ev-NVDA"}:
            ticker = path.rsplit("-", 1)[-1]
            source = _source(ticker)
            if model1_searchable and ticker == "NVDA":
                return httpx.Response(200, json={**source, "generationId": "structure", "type": "Chunk"})
            chunk = {**source, "text": f"{ticker} verified source paragraph."}
            if long_excerpts:
                chunk["text"] = f"{ticker} verified source paragraph. " * 100
                source.update({"text": chunk["text"], "excerpt": chunk["text"], "rawValue": chunk["text"]})
            foreign_chunk = {**chunk, "filingId": FILING_IDS["NVDA" if ticker == "AAPL" else "AAPL"],
                             "text": "FOREIGN DISCLOSURE"}
            return httpx.Response(200, json={**source, "supportingChunks": [foreign_chunk, chunk]})
        raise AssertionError(f"Unexpected SEC BFF request {request.method} {path}")

    return SecBffClient(
        base_url="http://fixture-bff", transport=httpx.MockTransport(respond)
    )


def _source(ticker):
    return {
        "id": f"ev-{ticker}",
        "evidenceId": f"ev-{ticker}",
        "filingId": FILING_IDS[ticker],
        "isActive": True,
        "generationId": "published",
        "itemCode": "8",
        "text": f"{ticker} reporting-period net sales.",
        "displayHtml": "<p>Display-only excerpt</p>",
    }


def create_app():
    from graph.primary_graphs.research_canvas_agent import workflow
    from graph.primary_graphs.research_canvas_agent.node.deep_research import (
        research_brief,
    )
    from graph.primary_graphs.research_canvas_agent.tools.research import sec_research
    from server.server import app

    trace = []
    sec_research.SecBffClient = lambda **kwargs: sec_client(trace)
    model = SecFixtureModel()
    workflow.research_canvas_agent = workflow.build_research_canvas_agent(
        model=model,
        canvas_agent=research_brief,
    )

    @app.get("/qa/sec-trace")
    async def read_trace():
        return {"requests": trace, "results": model.completed}

    return app
