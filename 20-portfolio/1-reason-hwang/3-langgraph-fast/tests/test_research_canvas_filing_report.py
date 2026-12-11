from unittest.mock import AsyncMock

import pytest

from graph.primary_graphs.research_canvas_agent.node.openui.panels.filing_report import (
    filing_report_blocks,
    select_filing_evidence,
)
from graph.primary_graphs.research_canvas_agent.prompts.compose import (
    PromptSelection,
    compose_prompt,
    select_prompt_profiles,
)


def test_filing_guidance_uses_requested_scope_and_reuses_only_relevant_profiles():
    assert select_prompt_profiles(
        "예시기업의 FY2026 10-K를 요약하고 차트로 보여줘."
    ) == PromptSelection("filings", "broad")
    assert select_prompt_profiles(
        "예시기업 10-Q의 핵심 수치 중 매출만 알려줘."
    ) == PromptSelection("filings", "focused")
    selection = select_prompt_profiles("10-K를 바탕으로 적정 가치와 DCF를 분석해 줘.")
    assert selection == PromptSelection("valuation", "broad", ("filings",))
    research = compose_prompt("공통 지침", phase="research", selection=selection)
    assert "read_filing_report" in research
    assert research.index("# Valuation research") < research.index("# Filing research")


def _filing(date, cik="0000000001"):
    return {
        "accession": date,
        "issuer": "Example Co.",
        "cik": cik,
        "form": "10-K",
        "reportDate": date,
        "filingDate": "2026-11-01",
        "sourceUrl": "https://www.sec.gov/Archives/example.htm",
    }


def test_requested_filing_wins_when_prior_observation_is_also_available():
    prior = {"filing": _filing("2025-09-30")}
    current = {"filing": _filing("2026-09-30")}
    observations = {
        "first": {"tool": "read_filing_report", "payload": prior},
        "second": {"tool": "read_filing_report", "payload": current},
    }
    assert select_filing_evidence("2026-09-30 결산 10-K 요약", observations) == current
    observations["first"]["payload"]["filing"]["cik"] = "0000000002"
    assert select_filing_evidence("2026-09-30 결산 10-K 요약", observations) is None


def test_filing_chart_and_requested_table_share_verified_values():
    periods = ["2025-09-30", "2026-09-30"]
    payload = {
        "unit": "USD",
        "filing": _filing(periods[1]),
        "rows": [
            {"periodEnd": day, "revenue": revenue, "operatingMarginPct": margin}
            for day, revenue, margin in zip(
                periods, [12_000_000, 16_000_000], [9.0, 10.0], strict=True
            )
        ],
        "segmentRevenue": [
            {
                "axis": axis,
                "segment": "Example Services",
                "unit": "USD",
                "periodEnd": day,
                "revenue": value,
            }
            for axis in ("ProductOrServiceAxis", "StatementBusinessSegmentsAxis")
            for day, value in zip(periods, [5_000_000, 7_000_000], strict=True)
        ],
    }
    blocks = {
        panel.title: panel.body
        for panel in filing_report_blocks(payload, None, "ES 매출을 그래프와 표로 보여줘.")
    }
    chart = blocks["과거 같은 기간과 실적 비교"]
    table = blocks["비교 수치"]
    assert 'Chart("bar"' in chart
    assert '"date": "2025-09-30", "매출 (백만 USD)": 12.0, "Example Services 매출 (백만 USD)": 5.0' in chart
    assert '["Example Services 매출 (백만 USD)", 5.0, 7.0]' in table
    payload["rows"][0]["operatingMarginPct"] = None
    summary = {
        panel.title: panel.body
        for panel in filing_report_blocks(payload, None, "공시를 요약해 줘.")
    }
    summary_chart = summary["과거 같은 기간과 실적 비교"]
    assert '"영업이익률 (%)": null' in summary_chart
    assert '"영업이익률 (%)": 10.0' in summary_chart
    assert '{"series": ["영업이익률 (%)"], "format": "percent"}' in summary_chart
    assert "비교 수치" not in summary


def test_business_excerpt_comes_from_item_one_and_reaches_narrative_model():
    from graph.primary_graphs.research_canvas_agent.node.turn_execution import (
        _synthesis_observation,
    )
    from graph.primary_graphs.research_canvas_agent.tools.research.filing_evidence import (
        _excerpts,
    )

    filing = _filing("2026-01-25")
    business = "Example Co. designs and sells accelerated computing systems for customers in data centers, and provides enterprise software for managing those systems."
    risk = "The company faces potential supply delays in many major markets and might lose customers and revenue if it cannot deliver its products on time."
    source = f"<p>Item 1. Business</p><p>{business}</p><p>Item 1A. Risk Factors</p><p>{risk}</p>"
    excerpts = _excerpts(source, filing)
    context = _synthesis_observation({
        "tool": "read_filing_report",
        "payload": {"filing": filing, "excerpts": excerpts},
    }, "rows")

    assert context["filing"]["issuer"] == "Example Co."
    assert context["excerpts"][0] == {
        "topic": "business", "text": business, "sourceUrl": filing["sourceUrl"], "itemCode": "1",
    }
    assert context["excerpts"][1]["itemCode"] == "1A"


def test_current_report_excerpts_keep_each_event_with_its_own_item():
    from graph.primary_graphs.research_canvas_agent.tools.research.filing_evidence import _excerpts

    filing = {**_filing("2026-01-25"), "form": "8-K"}
    result = _excerpts(
        "<h2>Item 5.02 Appointment</h2><p>The board appointed a new director.</p>"
        "<h2>Item 9.01 Exhibits</h2><p>Exhibit 99.1</p><p>Signatures</p>", filing,
    )
    assert [entry["itemCode"] for entry in result] == ["5.02", "9.01"]
    assert "appointed" in result[0]["text"] and "Exhibits" not in result[0]["text"]
    assert "Exhibit 99.1" in result[1]["text"] and "Signatures" not in result[1]["text"]


@pytest.mark.asyncio
async def test_latest_current_report_uses_submission_date(monkeypatch):
    from graph.primary_graphs.research_canvas_agent.tools.research import filing_evidence

    latest = {**_filing("2026-04-01"), "form": "8-K", "filingDate": "2026-04-16"}
    earlier = {**_filing("2026-04-12"), "form": "8-K", "filingDate": "2026-04-13"}
    monkeypatch.delenv("SEC_USER_AGENT", raising=False)
    monkeypatch.setattr(filing_evidence, "_stored_filings", AsyncMock(return_value=[earlier, latest]))
    document = AsyncMock(return_value=("<p>Item 5.02 Appointment</p>", True))
    monkeypatch.setattr(filing_evidence, "_document", document)

    result = await filing_evidence.read_filing_evidence("NVDA", "8-K")
    assert result["filing"]["filingDate"] == latest["filingDate"]
    assert document.await_count == 1
