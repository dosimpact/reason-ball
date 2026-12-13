"""Numerical anchors, validation and end-to-end tool / panel contracts."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage
from pydantic import ValidationError

from domains.research_canvas.valuation import ValuationRequest, value_scenario
from graph.agents.research_canvas_agent.nodes.deep_research import research_brief
from graph.agents.research_canvas_agent.nodes.openui.panels.valuation_model import (
    valuation_panel,
)
from graph.agents.research_canvas_agent.nodes.openui.program import (
    reachable_statements,
    statements,
)
from graph.agents.research_canvas_agent.prompts.compose import select_prompt_profiles
from graph.agents.research_canvas_agent.tools.research.valuation import (
    calculate_valuation,
)
from server.research_canvas.router import router

# Host index-dcf-visualizer/config/defaults.ts, dividend and buyback payouts combined.
INDEX = {"method": "index_dcf", "eps": 350, "growth_pct": 6, "payout_pct": 70, "roe_pct": 15,
             "discount_pct": 8.5, "terminal_growth_pct": 2.5}
BASE = {"discount_pct": 10, "terminal_growth_pct": 0}
FIRM = dict(**BASE, fcff=100, net_debt=100, shares=10)
FCFF = dict(**FIRM, method="fcff_dcf", growth_pct=0)
REVERSE = dict(**FIRM, method="reverse_dcf", price=90)
RIM = dict(**BASE, method="rim", book_per_share=40, roe_pct=15, payout_pct=100)
DDM = dict(**BASE, method="ddm", dividend_per_share=6, growth_pct=0)


def estimate(case, **changes):
    return value_scenario(ValuationRequest.model_validate({**case, **changes}))


@pytest.mark.parametrize(("case", "expected", "unit"), [
    (INDEX, 5577.332417231263, "지수 포인트"),
    (FCFF, 90, "USD/주"),
    (REVERSE, 0, "%"),
    (RIM, 60, "USD/주"),
    (DDM, 60, "USD/주"),
])
def test_five_models_recalculate_with_same_inputs(case, expected, unit):
    tool = calculate_valuation.invoke(case)
    assert tool["status"] == "ready" and tool["unit"] == unit
    assert tool["rows"][0]["value"] == pytest.approx(expected, abs=1e-8)
    values = [float(row[2].replace(",", "")) for row in tool["sensitivity"]]
    assert values[1] == pytest.approx(expected, abs=.01)
    if case["method"] == "reverse_dcf":
        assert values[0] < values[1] < values[2]
    else:
        assert values[0] > values[1] > values[2]
    assert estimate(tool["inputs"])["rows"] == tool["rows"]
    assert "가상 가정" in tool["source"]
    program = "\n".join(["root = Col([sample_model])", *valuation_panel("sample", tool)])
    parts = statements(program)
    assert reachable_statements(parts, "root").keys() == parts.keys()
    assert 'Query("research_canvas_valuation"' in program
    assert '@Run(sample_valuationData)' in program
    assert "sample_valuationData.sensitivity" in program
    assert "Input($sample_discount_pct" in program
    assert "가상 가정" in program and tool["methodology"] in program


def test_fcff_net_cash_and_reverse_round_trip():
    row = estimate(FCFF, net_debt=-100)["rows"][0]
    assert row["enterpriseValue"] == pytest.approx(1000)
    assert row["equityValue"] == pytest.approx(1100)
    assert row["perShare"] == pytest.approx(110)
    for growth in (-25, 6, 150):
        price = estimate(FCFF, growth_pct=growth)["rows"][0]["value"]
        reverse = estimate(REVERSE, price=price)["rows"][0]
        assert reverse["value"] == pytest.approx(growth)
        assert reverse["perShare"] == pytest.approx(price)


def test_rim_retains_income_and_ddm_starts_with_next_dividend():
    assert estimate(RIM, roe_pct=10)["rows"][0]["value"] == pytest.approx(40)
    # B1=43. RI1=2. RI2=2.15 then flat.
    assert estimate(RIM, years=1, payout_pct=50)["rows"][0]["value"] == pytest.approx(40 + (2 + 21.5) / 1.1)
    assert estimate(DDM, years=1, growth_pct=5)["rows"][0]["value"] == pytest.approx(63)


def test_invalid_or_unattainable_inputs_do_not_emit_spurious_prices():
    assert estimate(REVERSE, net_debt=-1000)["status"] == "no_solution"
    assert estimate(REVERSE, price=1e17)["status"] == "no_solution"
    for case in [INDEX, FCFF, REVERSE, RIM, DDM]:
        for g in (case["discount_pct"], case["discount_pct"] + 1):
            result = estimate(case, terminal_growth_pct=g)
            assert result["status"] == "invalid" and not result["rows"]
    assert estimate(INDEX, roe_pct=2.5)["status"] == "invalid"
    assert estimate(FCFF, net_debt=None)["status"] == "invalid"
    assert estimate(REVERSE, growth_pct=3)["status"] == "invalid"
    assert estimate(DDM, terminal_growth_pct=9.5)["sensitivity"][1][3] == "산출 불가"
    for bad in ({"shares": 0}, {"years": 4.5}, {"fcff": float("nan")}, {"fcff": True}, {"fcff": -1}):
        with pytest.raises(ValidationError):
            estimate(FCFF, **bad)


def test_sources_are_distinct_from_the_editable_scenario():
    assert calculate_valuation.invoke({**FCFF, "basis": "mixed"})["status"] == "invalid"
    note = "FY2025 공시 · 순부채, 주식 수. 나머지는 가정"
    sourced = calculate_valuation.invoke({**FCFF, "basis": "mixed", "source_note": note})
    program = "\n".join(valuation_panel("model", sourced))
    assert note in program and "초기 입력" in program
    assert note not in next(line for line in program.splitlines() if "Query(" in line)
    assert "사용자 입력" in calculate_valuation.invoke({**INDEX, "basis": "user"})["source"]


def test_model_free_query_and_validation():
    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as client:
        for inputs in (INDEX, FCFF, REVERSE, RIM, DDM):
            result = client.get("/valuation", params=inputs)
            assert result.status_code == 200
            assert result.headers["cache-control"] == "no-store"
            assert result.json() == estimate(inputs)
        assert client.get("/valuation", params={**FCFF, "shares": ""}).status_code == 422
        assert client.get("/valuation", params={**REVERSE, "net_debt": -1000}).json()["status"] == "no_solution"


@pytest.mark.parametrize("question", ["Index DCF", "Reverse DCF", "FCFF", "RIM으로 계산", "DDM", "잔여이익모형", "배당할인"])
def test_profiles_activate_for_each_method(question):
    assert select_prompt_profiles(question).primary == "valuation"


@pytest.mark.asyncio
async def test_research_agent_records_valuation_for_canvas():
    class Model(FakeMessagesListChatModel):
        def bind_tools(self, tools, **kwargs):
            assert "calculate_valuation" in {candidate.name for candidate in tools}
            return self

    model = Model(responses=[
        AIMessage(content="", tool_calls=[{"name": "calculate_valuation", "args": FCFF, "id": "calculation"}]),
        AIMessage(content="가상 FCFF 기준 주당 90 USD"),
    ])
    result = await research_brief(model, "FCFF DCF 가상 예시", None, None, lambda _: None)
    observation = result.observations["observation_1"]
    assert observation["tool"] == "calculate_valuation"
    assert observation["payload"]["rows"][0]["value"] == pytest.approx(90)


@pytest.mark.asyncio
async def test_unsolved_reverse_dcf_preserves_the_calculation_error():
    class Model(FakeMessagesListChatModel):
        def bind_tools(self, tools, **kwargs):
            return self

    model = Model(responses=[
        AIMessage(content="", tool_calls=[{
            "name": "calculate_valuation", "args": {**REVERSE, "net_debt": -1000}, "id": "calculation",
        }]),
        AIMessage(content="검산할 수 없습니다."),
    ])
    result = await research_brief(model, "Reverse DCF", None, None, lambda _: None)
    assert not result.observations and "해가 없습니다" in result.brief


@pytest.mark.parametrize("reverse_order", [False, True])
def test_matching_earnings_calculator_uses_one_live_sensitivity_panel(reverse_order):
    from graph.agents.research_canvas_agent.nodes.openui.panels.valuation_scenario import (
        combine_scenarios,
        scenario_view,
    )
    from graph.agents.research_canvas_agent.schemas import PanelPlan

    initial = PanelPlan(type="earnings_scenario", title="계산기", baseline_eps=5, baseline_multiple=20, scenario_currency="USD")
    sensitive = initial.model_copy(update={"scenario_view": "sensitivity", "scenario_multiples": [15, 20, 25]})
    views = [sensitive, initial] if reverse_order else [initial, sensitive]
    other = initial.model_copy(update={"baseline_eps": 10})
    result = combine_scenarios([*views, other])
    assert result == [sensitive, other]
    program = "\n".join(scenario_view("quote", result[0]))
    assert program.count("Input(") == 2 and program.count("기준 평가액") == 1
    assert "@Round($quote_eps * $quote_multiple,2)" in program
    assert "@Round($quote_eps * 1.0 * $quote_multiple,2)" in program
    assert '"입력 PER " + $quote_multiple' in program


def test_matching_earnings_calculators_across_operations_share_controls_only_within_batch():
    from graph.agents.research_canvas_agent.nodes.openui.panels.valuation_scenario import (
        scenario_view,
    )
    from graph.agents.research_canvas_agent.schemas import PanelPlan

    panel = PanelPlan(type="earnings_scenario", title="계산기", baseline_eps=5, baseline_multiple=20, scenario_currency="USD")
    bindings = {}
    first = statements("\n".join(scenario_view("first", panel, bindings, {})))
    sensitive = panel.model_copy(update={"scenario_view": "sensitivity"})
    second = "\n".join(scenario_view("second", sensitive, bindings, first))
    assert "$second_eps" not in second and "$first_eps * $first_multiple" in second
    separate = "\n".join(scenario_view("third", sensitive, {}, first))
    assert "$third_eps * $third_multiple" in separate and "$first_eps" not in separate


@pytest.mark.parametrize(("case", "expected", "axis"), [
    ({"method": "rim", "terminal_mode": "zero", "book_per_share": 100, "roe_pct": 12, "discount_pct": 10,
          "payout_pct": 50, "years": 5}, 108.4533601902503, "ROE"),
    ({"method": "index_dcf", "terminal_mode": "fixed_payout", "eps": 200, "payout_pct": 50, "growth_pct": 5,
          "years": 5, "discount_pct": 9, "terminal_growth_pct": 3}, 1871.541637256099, "영구성장률"),
])
def test_terminal_mode_tool_panel_and_query(case, expected, axis):
    result = calculate_valuation.invoke(case)
    assert result["status"] == "ready"
    assert result["rows"][0]["value"] == pytest.approx(expected)
    assert result["sensitivityAxis"] == axis
    assert result["sensitivity"][1][2] == f"{expected:,.2f}"
    assert result["sensitivity"][1][1] != result["sensitivity"][1][3]
    program = "\n".join(valuation_panel("sample", result))
    assert f'terminal_mode:"{case["terminal_mode"]}"' in program
    assert f"{axis} +0.5%p" in program
    if case["terminal_mode"] == "zero":
        assert "terminal_growth_pct" not in program
        assert result["rows"][0]["terminalPV"] == 0
        assert estimate(case, terminal_growth_pct=2)["status"] == "invalid"
    else:
        assert "roe_pct" not in program
        assert estimate(case, terminal_growth_pct=9)["status"] == "invalid"
        assert estimate(case, payout_pct=25)["rows"][0]["value"] == pytest.approx(expected / 2)
    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as client:
        assert client.get("/valuation", params=case).json() == estimate(case)


def test_terminal_modes_are_not_interchangeable():
    assert estimate(RIM, terminal_mode="fixed_payout")["status"] == "invalid"
    assert estimate(INDEX, terminal_mode="zero")["status"] == "invalid"
    assert estimate(DDM, terminal_growth_pct=None)["status"] == "invalid"


@pytest.mark.asyncio
@pytest.mark.parametrize(("question", "mode", "expected"), [
    ("FCFF를 계산해 줘", "auto", 1),
    ("FCFF를 채팅으로만 알려 줘", "auto", 0),
    ("FCFF를 계산해 줘", "answer", 0),
])
async def test_completed_calculation_without_agent_edit_creates_one_panel(monkeypatch, question, mode, expected):
    from graph.agents.research_canvas_agent.nodes import turn_execution
    from graph.agents.research_canvas_agent.nodes.deep_research import ResearchResult
    from graph.agents.research_canvas_agent.schemas import Request

    item = {"tool": "calculate_valuation", "payload": calculate_valuation.invoke(FCFF)}
    observed = {"one": item, "again": item}
    document = {"blocks": [], "program": 'root = Col([note])\nnote = Card([Text("original")])'}

    async def agent(*args, **kwargs):
        return ResearchResult("90 USD", observed)

    async def stage(candidate, edits, selected):
        assert candidate == document and selected == []
        patch = edits[0]["patches"][0]
        assert patch["program"].count('Query("research_canvas_valuation"') == 1
        assert "note," in patch["program"]
        return {**candidate, "program": patch["program"] + '\nnote = Card([Text("original")])'}

    monkeypatch.setattr(turn_execution, "stage_draft_edits", stage)
    _, connected = turn_execution.build_turn_execution(model=object(), canvas_agent=agent)
    emitted = []
    request = Request(question=question, program=document["program"], contextMode=mode)
    _, draft = await connected({"messages": []}, request, document, emitted.append)
    assert isinstance(draft, dict)
    assert len([event for event in emitted if event["type"] == "patch"]) == expected
    if expected:
        assert turn_execution._valuation_patch(draft, observed) is None
        assert turn_execution._valuation_patch(draft, {"other": {"tool": "calculate_valuation",
            "payload": calculate_valuation.invoke({**FCFF, "discount_pct": 5})}})
    else:
        assert draft == document


def test_rejected_ddm_remains_editable_but_does_not_compete_with_valid_retry():
    from graph.agents.research_canvas_agent.nodes.turn_execution import _valuation_patch
    from graph.agents.research_canvas_agent.tools.research.valuation import calculate_valuation

    rejected = calculate_valuation.invoke(dict(DDM, discount_pct=7, growth_pct=7, terminal_growth_pct=7))
    observations = {"rejected_ddm": {"tool":"calculate_valuation", "payload": rejected}}
    patch = _valuation_patch({}, observations)
    assert patch and patch["program"].count('Query("research_canvas_valuation"') == 1
    assert "수렴하지 않습니다" in patch["program"] and not rejected["rows"]
    assert "영구성장률 (%)" in patch["program"] and '입력' in patch["program"]
    observations["fixed"] = {"tool":"calculate_valuation", "payload":calculate_valuation.invoke(DDM)}
    valid = _valuation_patch({},observations)
    assert valid and valid["program"].count('Query("research_canvas_valuation"')==1
    assert "수렴하지 않습니다" not in valid["program"]
