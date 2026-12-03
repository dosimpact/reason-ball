from graph.primary_graphs.research_canvas_agent.node.openui.panels.market_programs import business_cycle
from graph.primary_graphs.research_canvas_agent.node.openui.program import reachable_statements, statements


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
