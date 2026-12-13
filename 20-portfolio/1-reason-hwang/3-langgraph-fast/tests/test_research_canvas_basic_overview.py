"""Single-issuer fast path, separate from fiscal, graph and follow-up analysis."""

from types import SimpleNamespace

import pytest

from graph.agents.research_canvas_agent.nodes.basic_overview import (
    basic_issuer,
    run_overview,
)
from graph.agents.research_canvas_agent.nodes.openui.panels.basic_overview import (
    introduction_patch,
)
from graph.agents.research_canvas_agent.schemas import Request


@pytest.mark.parametrize(
    "question",
    [
        "MSFT의 주요 사업과 최근 3개 회계연도 매출·영업이익률을 담은 기업 소개 캔버스를 만들어 줘.",
        "ABC 최근 4개 공시 분기 순이익을 표로 보여줘",
        "ABC 10-K 그래프에서 사업과 공급 위험을 소개하는 캔버스를 만들어 줘.",
        "ABC와 XYZ 기업 소개 캔버스를 만들어 줘.",
        "ABC 기업 소개 캔버스를 만들어 줘. 적정 가치도 분석해.",
        "005930.KS 기업 소개 캔버스를 만들어 줘.",
    ],
)
def test_explicit_or_compound_request_uses_normal_research(question):
    assert basic_issuer(Request(question=question, contextMode="auto")) is None


def test_basic_request_must_be_a_fresh_unqualified_turn():
    q = Request(question="FOO 기업 소개 캔버스를 만들어 줘.", contextMode="auto")
    assert basic_issuer(q) == "FOO"
    for updates in (
        {"contextMode": "answer"},
        {"program": "root = Col([])"},
        {"skillIds": ["quarterly-financials"]},
        {"history": [{"role": "user", "text": "continued"}]},
    ):
        assert basic_issuer(q.model_copy(update=updates)) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("timeout", [False, True])
async def test_one_summary_uses_excerpts_but_edit_keeps_full_sources(timeout):
    calls, prompts = [], []
    guard = SimpleNamespace(observations={}, _emit_activity=lambda *args: None)
    url = "https://www.sec.gov/Archives/test"
    years = [
        {
            "periodEnd": f"{year}-12-31",
            "revenueBillions": year / 100,
            "operatingIncomeBillions": -1,
            "operatingMarginPct": -5,
            "filingUrl": url,
        }
        for year in range(2022, 2025)
    ]

    async def filing(args):
        calls.append(args["form"])
        annual = args["form"] == "10-K"
        excerpt = {
            "topic": "business" if annual else "managementDiscussion",
            "text": "Public financial evidence.",
        }
        return {
            "ticker": "FOO",
            "status": "ready",
            "excerpts": [excerpt, excerpt],
            "filing": {
                "form": args["form"],
                "sourceUrl": url,
                "filingDate": "2025-04-10",
                "reportDate": "2024-12-31" if annual else "2025-03-31",
            },
            "unused": "private-placeholder",
            "rows": []
            if annual
            else [
                {
                    "periodStart": "2025-01-01",
                    "periodEnd": "2025-03-31",
                    "unit": "USD",
                    "revenue": 345600000,
                    "filingUrl": url,
                }
            ],
        }

    async def annual(args):
        calls.append("annual")
        return {
            "ticker": "FOO",
            "status": "ready",
            "unit": "USD",
            "rows": years,
            "asOf": "2024-12-31",
            "evidenceKind": "annual_company_financials",
        }

    async def write(messages):
        prompts.append(messages[-1].content)
        if timeout:
            raise TimeoutError
        return {"business": "사업 소개", "risk": "위험 설명", "change": "최근 변화"}

    async def edit(args):
        calls.append("edit")
        return {"status": "staged"}

    def tool(name, fn):
        return SimpleNamespace(name=name, ainvoke=fn)

    result = await run_overview(
        "FOO",
        SimpleNamespace(with_structured_output=lambda *a, **kw: tool("writer", write)),
        tool("read_filing_report", filing),
        tool("read_company_filings", annual),
        tool("edit_canvas", edit),
        guard,
    )
    assert calls == ["10-K", "10-Q", "annual", "edit"] and len(prompts) == 1
    assert "unused" not in prompts[0] and "345600000" not in prompts[0]
    assert prompts[0].count("Public financial evidence.") == 2
    assert guard.observations["years"]["payload"]["rows"] == years
    assert "345.60" in result.text and "2025-03-31" in result.text
    program = introduction_patch(guard.observations)["program"]
    assert program.count("Chart(") == program.count("Table(") == 1
    assert all(row["periodEnd"] in program for row in years)
    assert ("공시 발췌" if timeout else "사업 소개") in program
