from graph.agents.research_canvas_agent.nodes.openui.panels.market_programs import business_cycle
from graph.agents.research_canvas_agent.nodes.openui.program import reachable_statements, statements


def test_business_cycle_records_monthly_choices_and_rationale_with_matching_cli():
    (panels, declarations), = business_cycle()
    program = f"root = Col([{','.join(panels)}])\n" + "\n".join(declarations)
    parts = statements(program)

    assert {"checklist", "save", "historyTable", "assessment", "$rationale"}.issubset(
        reachable_statements(parts, "root")
    )
    assert parts["$rationale"] == '$rationale = ""'
    assert 'TextArea($rationale,"판단 근거"' in parts["checklist"]
    assert parts["assessment"] == (
        "assessment = {month:chosenMonth,demand:$demand,credit:$credit,jobs:$jobs,"
        "rationale:@Trim($rationale),score:score,cli:@Round(chosen.value,2)}"
    )
    assert '@Append(@Filter($history,"month","!=",chosenMonth),assessment)' in parts["save"]
    assert '[m.month,m.demand,m.credit,m.jobs,m.rationale,m.score,m.cli]' in parts["historyTable"]
    assert parts["chosen"] == 'chosen = @Find(months,"date",chosenMonth)'
    assert parts["delta"] == "delta = latest.value - prev.value"


def test_business_cycle_uses_one_provider_to_make_checklist_records():
    snapshot = {
        "oecd": [{"date": "2024-05-01", "value": 99.05}, {"date": "2024-07-01", "value": 100.01}],
        "fred": [{"date": "2024-06-01", "value": 97.73}],
        "fetched": "2024-08-10", "fredUpdated": "2024-07-12", "common": [],
    }

    (_, declarations), = business_cycle(snapshot)
    parts = statements("\n".join(declarations))
    assert "2024-07-01" in parts["cli"]
    assert "2024-06-01" not in parts["cli"]
    assert parts["consecutivePair"] == "consecutivePair = false"
    assert "공통 관측월 미확인" in parts["cycleComparison"]
    assert "기록 기준 OECD 원자료" in parts["cycleCoverage"]
    assert "2024-07-12" in parts["cycleCoverage"]
    assert "OECD 관측월별 발표일 미확인" in parts["cycleCoverage"]


def test_business_cycle_uses_explicit_fred_fallback_when_oecd_is_unavailable():
    snapshot = {
        "oecd": [], "fred": [{"date": "2024-05-01", "value": 99.05}, {"date": "2024-06-01", "value": 100.01}],
        "fetched": "2024-08-10", "fredUpdated": None, "common": [],
    }

    (_, declarations), = business_cycle(snapshot)
    parts = statements("\n".join(declarations))
    assert "2024-06-01" in parts["cli"]
    assert parts["consecutivePair"] == "consecutivePair = true"
    assert "FRED 재배포 대체" in parts["cycleCoverage"]
    assert "OECD 원자료 관측값 미확인" in parts["cycleComparison"]
