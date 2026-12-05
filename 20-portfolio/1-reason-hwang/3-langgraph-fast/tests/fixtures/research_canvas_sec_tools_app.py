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
    "search_sec_companies",
    "list_sec_filings",
    "get_sec_filing_content",
    "get_sec_modeling_status",
    "get_sec_modeling_results",
    "search_sec_evidence",
    "query_sec_xbrl_facts",
    "get_sec_evidence",
}
QUESTION = "AAPL과 NVDA의 SEC 10-K 공시 매출을 비교해 채팅에 알려 줘."


def _call(name, args, call_id):
    return {"name": name, "args": args, "id": call_id}


class SecFixtureModel:
    """Exercise each capability using separate model turns for provenance checks."""

    def bind_tools(self, tools, **kwargs):
        registered = {tool.name for tool in tools}
        assert SEC_TOOLS <= registered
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
        if "discover-AAPL" not in completed:
            calls = [
                _call("search_sec_companies", {"ticker": ticker}, f"discover-{ticker}")
                for ticker in ISSUERS
            ]
        elif "list-AAPL" not in completed:
            calls = [
                _call(
                    "list_sec_filings",
                    {"cik": cik, "formType": "10-K"},
                    f"list-{ticker}",
                )
                for ticker, (cik, _) in ISSUERS.items()
            ]
        elif "search" not in completed:
            cik, accession = ISSUERS["AAPL"]
            calls = [
                _call(
                    "get_sec_modeling_status",
                    {"cik": cik, "accessionNo": accession},
                    "publication",
                ),
                _call(
                    "get_sec_modeling_results",
                    {"cik": cik, "accessionNo": accession, "stage": 2},
                    "published-results",
                ),
                _call(
                    "get_sec_filing_content",
                    {"cik": cik, "accessionNo": accession, "query": "Net sales"},
                    "original",
                ),
                _call(
                    "search_sec_evidence",
                    {"filingIds": SCOPED_ISSUERS, "query": "sales"},
                    "search",
                ),
                _call("query_sec_xbrl_facts", {"filingIds": SCOPED_ISSUERS}, "facts"),
            ]
        elif "detail" not in completed:
            calls = [
                _call("get_sec_evidence", {"evidenceId": "ev-AAPL"}, "detail"),
                _call(
                    "get_sec_evidence", {"evidenceId": "colliding"}, "ambiguous-detail"
                ),
                _call(
                    "get_sec_evidence", {"evidenceId": "ungrounded"}, "unknown-detail"
                ),
                _call(
                    "query_sec_xbrl_facts",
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


def sec_client(trace):
    def respond(request):
        path = request.url.path.removeprefix("/api/sec/")
        body = json.loads(request.content) if request.content else None
        trace.append((request.method, path, body))
        if path == "companies":
            ticker = request.url.params["ticker"]
            return httpx.Response(
                200,
                json={
                    "items": [
                        {"ticker": ticker, "cik": ISSUERS[ticker][0], "name": ticker}
                    ],
                    "total": 1,
                },
            )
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
            return httpx.Response(
                200,
                json={
                    "stages": {
                        "2": {
                            "generationId": "published",
                            "publishedAt": "2025-11-01T12:00:00Z",
                        },
                        "3": None,
                    }
                },
            )
        if path.endswith("/results/2"):
            return httpx.Response(
                200,
                json={
                    "generationId": "published",
                    "items": [_source("AAPL")],
                    "total": 1,
                },
            )
        if path == "modeling/search":
            assert body["filingIds"] == SCOPED_ISSUERS
            return httpx.Response(
                200,
                json={
                    "items": [
                        {**_source(ticker), "evidenceIds": ["colliding"]}
                        for ticker in ISSUERS
                    ]
                },
            )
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
        if path == "modeling/evidence/ev-AAPL":
            return httpx.Response(200, json=_source("AAPL"))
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
