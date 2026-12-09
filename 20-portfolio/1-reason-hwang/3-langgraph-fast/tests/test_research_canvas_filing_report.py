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
    assert context["excerpts"] == [{
        "topic": "business", "text": business, "sourceUrl": filing["sourceUrl"], "itemCode": "1",
    }]
