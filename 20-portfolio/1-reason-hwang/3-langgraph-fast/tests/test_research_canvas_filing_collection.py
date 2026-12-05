import json
from datetime import date, timedelta

import httpx
import pytest

from domains.sec_tools.tools import SecBffClient
from domains.tenk.sec_client import SecClient
from graph.primary_graphs.research_canvas_agent.tools.research import filing_collection

_CIK = "0001045810"
_COMPLETED = {"companiesProcessed": 1, "filingsSynced": 2, "downloaded": 2, "failed": 0}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("issuer", "response", "expected"),
    [
        ("existing", "event: completed\ndata: " + json.dumps(_COMPLETED) + "\n\n", "collected"),
        ("new", "event: completed\ndata: " + json.dumps(_COMPLETED) + "\n\n", "collected"),
        ("existing", 'event: progress\ndata: {"failed":0}\n\n', "not_collected"),
        ("unknown", "", "not_collected"),
        ("mismatch", "", "not_collected"),
    ],
)
async def test_filing_collection_scopes_the_filing_job_to_exact_company(
    monkeypatch, issuer, response, expected,
):
    requests = []

    def respond(request):
        requests.append(request)
        if request.url.path == "/api/sec/companies":
            assert request.method == "GET"
            assert request.url.params["ticker"] == "NVDA"
            items = [{"ticker": "NVDA", "cik": _CIK}] if issuer == "existing" else []
            return httpx.Response(200, json={"items": items, "pagination": {"hasNextPage": False}})
        assert request.method == "POST"
        if request.url.path == "/api/sec/companies/NVDA/ensure":
            if issuer == "unknown":
                return httpx.Response(404)
            ticker = "NVDAX" if issuer == "mismatch" else "NVDA"
            return httpx.Response(200, json={"ticker": ticker, "cik": _CIK})
        assert request.url.path == "/api/sec/company-filing-sync-jobs"
        return httpx.Response(200, text=response)

    transport = httpx.MockTransport(respond)
    monkeypatch.setattr(
        filing_collection, "SecClient", lambda: SecClient("http://sec.test", transport=transport),
    )
    monkeypatch.setattr(
        filing_collection, "SecBffClient",
        lambda base_url: SecBffClient(base_url, transport=transport),
    )
    report_date = (date.today() - timedelta(days=90)).isoformat()

    result = await filing_collection.collect_missing_sec_filings("NVDA", report_date)

    assert result["status"] == expected
    paths = ["/api/sec/companies"]
    if issuer != "existing":
        paths.append("/api/sec/companies/NVDA/ensure")
    if issuer in {"existing", "new"}:
        paths.append("/api/sec/company-filing-sync-jobs")
    assert [request.url.path for request in requests] == paths
    if issuer in {"existing", "new"}:
        assert json.loads(requests[-1].content) == {
            "ciks": [_CIK],
            "tickers": [],
            "downloadDocuments": True,
            "refreshArchive": False,
            "since": report_date,
            "years": 2,
        }


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("ticker", "report_date"),
    [("^GSPC", ""), ("NVDA", "2020-03-31"), ("NVDA", "2026-02-30")],
)
async def test_filing_collection_rejects_invalid_scope_before_contacting_service(
    monkeypatch, ticker, report_date,
):
    def blocked(*args, **kwargs):
        pytest.fail("Out-of-scope collection must not contact the SEC service")

    monkeypatch.setattr(filing_collection, "SecBffClient", blocked)

    result = await filing_collection.collect_missing_sec_filings(ticker, report_date)

    assert result["status"] == "not_collected"
