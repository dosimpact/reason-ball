import json
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage
from pydantic import ValidationError

from domains.research_canvas.data import ResearchCanvasDataError
from graph.agents.research_canvas_agent.nodes.conversation import (
    conversation_channels,
    managed_result_receiver,
    project_conversation,
)
from graph.agents.research_canvas_agent.nodes.openui.program import (
    append_children,
    reachable_statements,
    scoped_patch,
    statements,
)
from graph.agents.research_canvas_agent.nodes.openui.rendering import (
    _visual_program,
)
from graph.agents.research_canvas_agent.nodes.turn_execution import (
    _draft_request,
)
from graph.agents.research_canvas_agent.schemas import PanelPlan, Request
from graph.agents.research_canvas_agent.workflow import (
    build_research_canvas_agent,
)
from graph.identifiers import RESEARCH_CANVAS_COMMIT_NODE
from graph.subgraphs.openui_output.workflow import GeneratedUI

PROGRAM = (
    "root = Col([left,right],3)\n"
    'left = Card([Title("금리"),Text("금리 추이")])\n'
    'right = Card([Title("고용"),Text("고용 추이")])'
)
CANVAS = [
    {
        "id": "left",
        "title": "금리",
        "statement": "left",
        "query": {"type": "fred", "series": "FEDFUNDS"},
        "x": 0,
    },
    {
        "id": "right",
        "title": "고용",
        "statement": "right",
        "query": {"type": "fred", "series": "UNRATE"},
        "x": 12,
    },
]


def test_duplicate_turn_ids_rejected_on_write_and_recovered_from_historical_documents():
    history = [
        {"id": "duplicate", "question": "First"},
        {"question": "Unnamed"},
        {"id": "duplicate", "question": "Last"},
        {"id": "legacy-turn:0", "question": "Named collision"},
    ]
    with pytest.raises(ValueError, match="turn IDs must be unique"):
        conversation_channels(history)

    restored = project_conversation({"canvasDocument": {"conversation": history}})
    assert restored == [{"question": "First"}, *history[1:]]
    assert project_conversation(conversation_channels(restored)) == restored


@pytest.mark.parametrize("count", [25, 100, 101])
def test_request_canvas_block_limit(count):
    blocks = [
        {"id": f"panel_{index}", "title": f"Panel {index}", "statement": f"panel_{index}"}
        for index in range(count)
    ]
    root = "root = Col([" + ", ".join(block["statement"] for block in blocks) + "])"
    content = "\n".join(
        f'{block["statement"]} = Card([Text("{"sample " * 100}")])' for block in blocks
    )
    payload = {
        "question": "Add a panel",
        "program": f"{root}\n{content}",
        "canvas": blocks,
        "selectedIds": [blocks[-1]["id"]],
    }
    if count == 101:
        with pytest.raises(ValidationError, match="canvas"):
            Request.model_validate(payload)
    else:
        assert len(Request.model_validate(payload).canvas) == count


class ResearchCanvasModel:
    def __init__(self, plan, proposals=()):
        self.plan = plan
        self.proposals = iter(proposals)
        self.planning = []
        self.edits = []
        self.answers = []

    def with_structured_output(self, schema, **_kwargs):
        model = self

        class Planner:
            async def ainvoke(self, messages):
                if schema is GeneratedUI:
                    model.edits.append(json.loads(messages[-1].content))
                    return {"program": next(model.proposals)}
                model.planning.append(json.loads(messages[-1].content))
                return model.plan

        return Planner()

    async def ainvoke(self, messages):
        self.answers.append(json.loads(messages[-1].content))
        return AIMessage(content="왼쪽은 금리 차트입니다.")


@pytest.fixture(autouse=True)
def isolate_research_loop(monkeypatch):
    async def empty_brief(*args):
        return SimpleNamespace(brief="", observations={})
    monkeypatch.setattr("graph.agents.research_canvas_agent.nodes.turn_execution.research_brief", empty_brief)


async def valid(_program):
    return []


async def custom(graph, **payload):
    return [event async for event in graph.astream(payload, stream_mode="custom")]


@pytest.mark.asyncio
async def test_auto_follow_up_reads_only_left_panel():
    model = ResearchCanvasModel({"explain_canvas": True, "context_ids": ["left"]})
    reads = []

    async def reader(query):
        reads.append(query.series)
        return {"rows": [{"date": "2026-10-01", "value": 3.0}], "source": "FRED"}

    graph = build_research_canvas_agent(model=model, reader=reader)
    history = [{"role": "user", "text": "금리와 고용 차트를 보여줘."}]
    events = await custom(
        graph,
        question="왼쪽 차트를 설명해줘",
        canvas=CANVAS,
        program=PROGRAM,
        history=history,
    )

    assert [event["type"] for event in events] == ["status"] * 5 + ["answer", "done"]
    activity = [event["activity"] for event in events if "activity" in event]
    assert len(activity) == 2
    assert activity[0] == {
        "id": activity[1]["id"],
        "name": "FRED 지표 조회 (FEDFUNDS)",
        "status": "running",
    }
    assert activity[1] == {**activity[0], "status": "success"}
    assert "observations" not in json.dumps(activity)
    assert model.planning[0]["canvas"][0]["x"] == 0
    assert "program" not in model.planning[0]["canvas"][0]
    assert reads == ["FEDFUNDS"]
    answer = model.answers[0]
    assert answer["history"] == history
    assert answer["targets"][0]["id"] == "left"
    assert "금리 추이" in answer["targets"][0]["program"]
    assert answer["targets"][0]["observations"]["rows"][0]["value"] == 3.0


@pytest.mark.asyncio
@pytest.mark.parametrize("values_stream", [False, True])
async def test_selected_explanation_has_named_pinnable_answer_and_reports_failure(values_stream):
    model = ResearchCanvasModel({})

    async def reader(_query):
        raise ResearchCanvasDataError("응답 실패")

    graph = build_research_canvas_agent(model=model, reader=reader, validator=valid)
    payload = {
        "question": "선택한 차트를 설명해줘.",
        "canvas": CANVAS,
        "program": PROGRAM,
        "selectedIds": ["right"],
        "contextMode": "answer",
    }
    if values_stream:
        results = [value async for value in graph.astream(payload, stream_mode="values")]
        result = results[-1]
    else:
        result = await graph.ainvoke(payload)
    assert not model.planning
    assert result["result"]["patches"] == []
    assert "explanation = Card(" in result["result"]["inlineChatProgram"]
    assert "answerProgram" not in result["result"]
    assert result["program"] is None
    assert result["selectedIds"] is None
    assert model.answers[0]["targets"][0]["id"] == "right"
    assert model.answers[0]["targets"][0]["observations"] == {"error": "응답 실패"}


@pytest.mark.asyncio
async def test_activity_reports_failed_read_without_revealing_provider_error():
    async def reader(_query):
        raise ResearchCanvasDataError("private provider error")

    events = await custom(
        build_research_canvas_agent(
            model=ResearchCanvasModel({}), reader=reader, validator=valid
        ),
        question="선택한 차트를 설명해줘.",
        canvas=CANVAS,
        program=PROGRAM,
        selectedIds=["right"],
        contextMode="answer",
    )

    running, failed = [event["activity"] for event in events if "activity" in event]
    assert running["status"] == "running"
    assert failed == {**running, "status": "error"}
    assert events[-1] == {"type": "done"}
    assert "private provider error" not in json.dumps(events)


def test_context_scope_rejects_missing_or_duplicate_panel_ids():
    payload = {"question": "선택한 블록", "canvas": CANVAS}
    with pytest.raises(ValueError, match="현재 리서치 캔버스"):
        Request.model_validate({**payload, "selectedIds": ["missing"]})
    with pytest.raises(ValueError, match="서로 다른 블록 ID"):
        Request.model_validate({**payload, "selectedIds": ["left", "left"]})


@pytest.mark.asyncio
async def test_edit_retries_patch_outside_declared_targets_and_preserves_other_declarations():
    replacement = 'right = Card([Title("고용"),Text("요약")])'
    model = ResearchCanvasModel(
        {"edit_selected": True, "edit_ids": ["right"]},
        [
            "root = Col([right])\n" + replacement,
            replacement,
        ],
    )

    async def check(program):
        assert statements(program) == {**statements(PROGRAM), "right": replacement}
        return []

    events = await custom(
        build_research_canvas_agent(model=model, validator=check),
        question="오른쪽 설명을 한 줄로 줄여줘.",
        program=PROGRAM,
        canvas=CANVAS,
        selectedIds=["right"],
    )
    patch = next(event for event in events if event["type"] == "patch")
    assert patch == {"type": "patch", "program": replacement, "selectedIds": ["right"]}
    assert not model.answers


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("question", "plan"),
    [
        ("두 차트 차이가 뭐야?", {"explain_canvas": True}),
        ("이 값의 의미는?", {}),
        ("좀 더 보기 쉽게", {"edit_selected": True}),
        ("선택한 차트 설명해줘", {"edit_selected": True, "edit_ids": ["other"]}),
        (
            "표로도 볼 수 있어?",
            {"panels": [{"title": "금리", "type": "fred", "series": "FEDFUNDS"}]},
        ),
    ],
)
async def test_auto_references_answer_without_an_explicit_valid_mutation(question, plan):
    model = ResearchCanvasModel(plan)

    async def reader(_query):
        return {"rows": [], "source": "FRED"}

    events = await custom(
        build_research_canvas_agent(model=model, reader=reader, validator=valid),
        question=question,
        program=PROGRAM,
        canvas=CANVAS,
        selectedIds=["left", "right"],
        contextMode="auto",
    )

    assert all(event["type"] != "patch" for event in events)
    assert [target["id"] for target in model.answers[0]["targets"]] == ["left", "right"]
    assert not model.edits


@pytest.mark.asyncio
async def test_auto_edit_can_target_a_block_outside_its_references():
    replacement = 'right = Card([Title("고용"),Text("요약")])'
    model = ResearchCanvasModel(
        {"edit_selected": True, "edit_ids": ["right"]}, [replacement]
    )

    events = await custom(
        build_research_canvas_agent(model=model, validator=valid),
        question="오른쪽 고용 블록의 설명만 한 줄로 줄여줘.",
        program=PROGRAM,
        canvas=CANVAS,
        selectedIds=["left"],
        contextMode="auto",
    )

    patch = next(event for event in events if event["type"] == "patch")
    assert patch == {"type": "patch", "program": replacement, "selectedIds": ["right"]}
    assert model.edits[0]["targetDeclarations"] == ["right"]
    assert [reference["title"] for reference in model.edits[0]["references"]] == ["금리"]


@pytest.mark.asyncio
async def test_auto_can_add_an_unrelated_top_level_panel_with_a_reference_selected():
    model = ResearchCanvasModel(
        {
            "add_to_canvas": True,
            "panels": [{"title": "금리", "type": "fred", "series": "FEDFUNDS"}],
        }
    )

    async def reader(_query):
        return {"rows": [], "source": "FRED"}

    events = await custom(
        build_research_canvas_agent(model=model, reader=reader, validator=valid),
        question="선택한 블록은 참고용으로 두고 최상위에 별도의 정책금리 표를 추가해줘.",
        program=PROGRAM,
        canvas=CANVAS,
        selectedIds=["left"],
        contextMode="auto",
    )

    patch = next(event for event in events if event["type"] == "patch")
    assert "root = Col([left,right," in patch["program"]
    assert "selectedIds" not in patch


@pytest.mark.asyncio
async def test_auto_quote_can_identify_the_requested_edit_target():
    quote = {"id": "right", "text": "고용 추이"}
    replacement = 'right = Card([Title("고용"),Text("요약")])'
    model = ResearchCanvasModel(
        {"edit_selected": True, "edit_ids": ["right"]}, [replacement]
    )

    events = await custom(
        build_research_canvas_agent(model=model, validator=valid),
        question="인용한 문장을 캔버스에서 수정해줘.",
        program=PROGRAM,
        canvas=CANVAS,
        quote=quote,
        contextMode="auto",
    )

    patch = next(event for event in events if event["type"] == "patch")
    assert patch == {"type": "patch", "program": replacement, "selectedIds": ["right"]}
    assert model.planning[0]["quote"] == model.edits[0]["quote"] == quote
    assert not model.answers


def test_scoped_patch_preserves_reactive_dependencies_and_named_children():
    code = """root = Col([parent],3)
parent = Card([Title("제목"),first,second,Col([Text("Query()"),Button("조회",Action([@Run(price)]))])])
first = Card([])
second = Card([])"""
    parts = statements(code)
    proper = parts["parent"].replace("제목", "요약")
    assert scoped_patch(proper, parts, {"parent"}, {"first", "second"}) == {
        "parent": proper
    }
    with pytest.raises(ValueError, match="배치"):
        scoped_patch(
            proper.replace("first,second", "second,first"),
            parts,
            {"parent"},
            {"first", "second"},
        )
    with pytest.raises(ValueError, match="조회와 액션"):
        scoped_patch(
            proper.replace("@Run(price)", "@Run(sec)"),
            parts,
            {"parent"},
            {"first", "second"},
        )
    with pytest.raises(ValueError, match="지정한 대상 선언만"):
        scoped_patch(
            proper + "; second = Card([])", parts, {"parent"}, {"first", "second"}
        )


def test_scoped_patch_edits_the_named_content_of_a_legacy_canvas_item():
    parts = statements(
        'root = CanvasItem("saved:note", "메모", [note])\n'
        'note = Card([Markdown("원본")])'
    )
    replacement = 'note = Card([Markdown("수정")])'
    assert scoped_patch(replacement, parts, {"note"}, {"note"}) == {"note": replacement}
    with pytest.raises(ValueError, match="조회와 액션"):
        scoped_patch(
            'note = CanvasItem("new:note", "메모", [Markdown("수정")])',
            parts,
            {"note"},
            {"note"},
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(("ticker", "question", "profile"), [
    ("NVDA", "NVDA에 대해서 소개하는 캔버스 만들어주세요.", "CUDA"),
    (
        "MSFT",
        "MSFT의 주요 사업과 최근 3개 회계연도 매출·영업이익률을 담은 기업 소개 캔버스를 만들어 줘.",
        "Azure",
    ),
])
async def test_overview_updates_complete_root_and_links_verified_sec_evidence(ticker, question, profile):
    reads = []

    async def reader(query):
        assert query.ticker == ticker
        reads.append(query.type)
        return {"rows": [], "source": "SEC", "sourceUrl": "https://www.sec.gov/example"}

    checked = []

    async def check(program):
        checked.append(statements(program))
        return []

    events = await custom(
        build_research_canvas_agent(reader=reader, validator=check),
        question=question,
    )
    patches = [event for event in events if event["type"] == "patch"]
    assert len(patches) == len(checked) >= 3
    assert set(reads) == {"sec", "price"}
    merged = {}
    for patch, candidate in zip(patches, checked, strict=True):
        assert "CanvasItem" not in patch["program"]
        changed = statements(patch["program"])
        merged.update(changed)
        assert merged == candidate
        assert set(changed) <= set(reachable_statements(merged, "root"))
    assert "profile" in merged["root"]
    assert merged["profile"].startswith("profile = RichTextEditor($profile_document")
    assert profile in merged["$profile_document"]
    assert "[사업 설명 원문](https://www.sec.gov/" in merged["sources"]
    assert 'Chart("bar",annualChartRows' in merged["trend"]
    assert "sec.annualFinancials" in merged["annual"]
    assert "sec.annualSegments" in merged["segmentRows"]


@pytest.mark.asyncio
async def test_price_and_rsi_share_one_query_across_turns():
    queries = []

    async def reader(query):
        queries.append(query)
        return {"rows": [], "source": "Yahoo Finance"}

    price = ResearchCanvasModel(
        {"panels": [{"type": "price", "ticker": "NVDA", "title": "가격", "count": 60}]}
    )
    first = await custom(
        build_research_canvas_agent(model=price, reader=reader, validator=valid),
        question="NVDA 일봉 가격 차트를 만들어줘.",
    )
    base = next(event["program"] for event in first if event["type"] == "patch")
    rsi = ResearchCanvasModel(
        {
            "panels": [
                {
                    "type": "price",
                    "ticker": "NVDA",
                    "title": "RSI",
                    "count": 120,
                    "indicators": [{"name": "RSI", "parameters": {"timeperiod": 14}}],
                }
            ]
        }
    )
    later = await custom(
        build_research_canvas_agent(model=rsi, reader=reader, validator=valid),
        question="동일 조건으로 RSI 차트를 추가해줘.",
        program=base,
        state={"ticker": "NVDA", "period": "120"},
    )
    added = next(event["program"] for event in later if event["type"] == "patch")
    assert "FinancialChartPlot(price)" in base
    assert "ResearchCanvasRsi(price,$rsiPeriod)" in added
    assert " = Query(" not in added
    assert '"RSI 계산 기간","봉"' in added
    assert len(queries) == 2 and all(query.instances == "[]" for query in queries)
    assert append_children(statements(base), ["another"]).endswith(",another],3)")


@pytest.mark.asyncio
async def test_inline_request_generates_visualization_only_in_answer():
    model = ResearchCanvasModel(
        {
            "explain_canvas": True,
            "inline": True,
            "panels": [{"type": "fred", "title": "연방기금금리", "series": "FEDFUNDS"}],
        }
    )

    async def reader(_query):
        return {"rows": [], "source": "FRED"}

    events = await custom(
        build_research_canvas_agent(model=model, reader=reader, validator=valid),
        question="채팅에 선택한 데이터 표를 보여줘.",
        program=PROGRAM,
        canvas=CANVAS,
        selectedIds=["left"],
    )
    assert all(event["type"] != "patch" for event in events)
    activity = [event["activity"] for event in events if "activity" in event]
    assert [item["status"] for item in activity] == ["running", "success"]
    assert activity[0]["id"] == activity[1]["id"]
    answer = next(event for event in events if event["type"] == "answer")
    assert 'Query("research_canvas_fred"' in answer["program"]
    assert "CanvasItem" not in answer["program"]


@pytest.mark.asyncio
async def test_visual_content_and_component_root_have_distinct_names():
    model = ResearchCanvasModel(
        {},
        [
            'root = Col([content])\ncontent = CanvasItem("new:note", "메모", [Text("설명")])',
            'root = Col([content])\ncontent = Card([Text("설명")])',
        ],
    )
    lines = await _visual_program(
        "panel",
        PanelPlan(title="설명", type="visual"),
        "안내 상자",
        None,
        "",
        [],
        {},
        model=model,
        check=valid,
    )
    assert statements("\n".join(lines)) == {
        "panel_content": "panel_content = Col([panel_nested_content])",
        "panel_nested_content": 'panel_nested_content = Card([Text("설명")])',
    }
    assert any("CanvasItem" in error for error in model.edits[1]["parserErrors"])


@pytest.mark.asyncio
async def test_visual_chart_retries_when_query_reference_is_unreachable():
    panel = PanelPlan(title="금리", type="visual", data_source="fred", series="FEDFUNDS")
    chart = 'Chart("line",rateData.rows,"date",["value"])'
    model = ResearchCanvasModel(
        {},
        [
            f'root = Col([content])\ncontent = Text("금리")\nunused = {chart}',
            f"root = Col([content])\ncontent = {chart}",
        ],
    )
    lines = await _visual_program(
        "panel",
        panel,
        "미국 금리 추이를 보여줘",
        panel.query(None),
        "rateData",
        ['rateData = Query("research_canvas_fred",{series:"FEDFUNDS"},{rows:[]})'],
        {"rows": [{"date": "2026-10-01", "value": 3.0}]},
        model=model,
        check=valid,
    )
    assert model.edits[1]["parserErrors"] == [
        "Bind displayed content to rateData through root."
    ]
    assert chart in model.edits[0]["presentationContext"]["instructions"]
    assert lines == [
        "panel_content = Col([panel_nested_content])",
        f"panel_nested_content = {chart}",
    ]


@pytest.mark.asyncio
async def test_visual_chart_passes_invalid_object_key_feedback_to_repair():
    broken = 'root = Col([content])\ncontent = Chart("bar",[{EPS:"3달러",주가:3*20}],"EPS",["주가"])'
    repaired = broken.replace("주가:", '"주가":')
    feedback = 'Invalid OpenUI object key. Quote object keys that contain non-ASCII characters, e.g. {"주가": 60}.'
    model = ResearchCanvasModel({}, [broken, repaired])
    checked = []

    async def validate(program):
        checked.append(program)
        return [feedback] if program == broken else []

    lines = await _visual_program(
        "panel", PanelPlan(title="가상 적정 주가", type="visual"), "EPS별 적정 주가를 보여줘",
        None, "", [], {}, model=model, check=validate,
    )
    assert checked == [broken, repaired]
    assert model.edits[1]["parserErrors"] == [feedback]
    assert model.edits[1]["invalidProgram"] == broken
    assert lines == [
        "panel_content = Col([panel_nested_content])",
        'panel_nested_content = Chart("bar",[{EPS:"3달러","주가":3*20}],"EPS",["주가"])',
    ]


@pytest.mark.asyncio
async def test_scenario_panel_title_describes_the_actual_sensitivity_table():
    proposed_title = "가상 민감도 표: EPS 3~7달러와 PER 10~30배"
    title = "가상 적정 주가 민감도 · 기준 EPS ±20%"
    model = ResearchCanvasModel({"panels": [{
        "type": "earnings_scenario", "title": proposed_title,
        "scenario_view": "sensitivity", "baseline_eps": 5, "baseline_multiple": 20,
        "scenario_multiples": [10, 15, 20, 25, 30], "sensitivity_pct": 20, "scenario_currency": "USD",
    }]})
    events = await custom(
        build_research_canvas_agent(model=model, validator=valid),
        question="가상의 EPS와 목표 PER을 바꿔 적정 주가 민감도를 비교해줘.",
    )
    patch, = [event for event in events if event["type"] == "patch"]
    program = patch["program"]
    block, = patch["blocks"]
    assert block["title"] == title
    assert f'{block["statement"]} = Card([Title("{title}")' in program
    assert '"-20%"' in program and '"+20%"' in program
    assert '["EPS 가정", "10배", "15배", "20배", "25배", "30배"]' in program
    assert "* 0.8 * 20.0" in program and "* 1.2 * 20.0" in program
    assert proposed_title not in json.dumps(events, ensure_ascii=False)


@pytest.mark.asyncio
async def test_selected_current_query_and_linked_literals_do_not_share_sibling_evidence():
    model = ResearchCanvasModel({})
    graph = build_research_canvas_agent(model=model, validator=valid)
    program = (
        "root = Col([annual, private],3)\n"
        'annual = Card([Title("연간 MDD"),stats,notes])\n'
        'stats = Table(["연도"],data.rows)\n'
        'data = Query("research_canvas_kospi_mdd",{},{rows:[]})\n'
        'notes = Markdown("[시세 근거](https://public.example/mdd)")\n'
        'private = Card([Text("SIBLING_LITERAL"),Text($privateTicker)])\n'
        '$privateTicker = "BASE_PRIVATE"'
    )
    evidence = {
        "tool": "research_canvas_kospi_mdd",
        "data": {"rows": [{"drawdownPct": -57.61}]},
    }
    canvas = [
        {"id": "mdd", "title": "MDD", "statement": "annual", "evidence": [evidence]},
        {
            "id": "private",
            "title": "다른 블록",
            "statement": "private",
            "evidence": [
                {"tool": "research_canvas_fred", "data": {"rows": ["SIBLING_QUERY"]}}
            ],
        },
    ]

    events = await custom(
        graph,
        question="선택한 MDD의 근거는?",
        canvas=canvas,
        program=program,
        selectedIds=["mdd"],
        contextMode="answer",
        state={"$privateTicker": "SIBLING_STATE"},
    )

    assert all("activity" not in event for event in events)
    answer = model.answers[0]
    target = answer["targets"][0]
    assert target["displayedEvidence"] == [evidence]
    assert "stats = Table" in target["program"]
    assert target["sourceLinks"] == ["https://public.example/mdd"]
    assert "SIBLING_" not in json.dumps(answer)


@pytest.mark.asyncio
@pytest.mark.parametrize("context_mode", [None, "answer", "auto"])
async def test_quotation_uses_named_static_subtree_and_ignores_unrelated_connector(
    context_mode,
):
    model = ResearchCanvasModel({})
    graph = build_research_canvas_agent(model=model, validator=valid)
    events = await custom(
        graph,
        question="이 수치의 근거는?",
        program=(
            "root = Col([fund])\n"
            'fund = Card([holdings,Markdown("[신고서](https://www.sec.gov/form13f)")])\n'
            'holdings = Card([Title("13F 보유 종목"),data])\n'
            'data = Table(["종목","보유가치"],[["AAPL",420]])'
        ),
        canvas=[
            {"id": "fund", "title": "펀드", "statement": "fund"},
            {
                "id": "holdings",
                "title": "13F 보유 종목",
                "statement": "holdings",
                "parentId": "fund",
                "evidence": [
                    {
                        "tool": "research_canvas_kospi_mdd",
                        "data": {"rows": [{"d": -57.61}]},
                    }
                ],
            },
        ],
        quote={"id": "holdings", "text": "AAPL"},
        contextMode=context_mode,
    )

    assert all(event["type"] != "patch" for event in events)
    assert bool(model.planning) == (context_mode == "auto")
    target = model.answers[0]["targets"][0]
    assert '["AAPL",420]' in target["program"]
    assert target["sourceLinks"] == ["https://www.sec.gov/form13f"]
    assert "displayedEvidence" not in target


@pytest.mark.asyncio
@pytest.mark.parametrize("legacy_fields", [{}, {"workbook": "liquidity"}])
async def test_new_canvas_research_precedes_planning_for_both_entry_points(legacy_fields):
    model = ResearchCanvasModel({"synthesize_evidence": True, "panels": [
        {"title": "금리", "type": "fred", "series": "FEDFUNDS"},
    ]})
    reads = []

    async def reader(query):
        reads.append(query.series)
        return {"rows": [{"date": "2026-01-01", "value": 3}], "source": "FRED"}

    async def investigate(model, question, ticker, read, status):
        from graph.agents.research_canvas_agent.schemas import FredQuery
        snapshot = await read(FredQuery(series="FEDFUNDS"))
        return SimpleNamespace(brief=f"FEDFUNDS {snapshot['rows'][0]['value']}%", observations={})

    events = await custom(
        build_research_canvas_agent(model=model, researcher=investigate, reader=reader, validator=valid),
        question="최근 금리 환경을 분석해줘", **legacy_fields,
    )
    assert reads == ["FEDFUNDS"]
    assert model.planning[0]["researchBrief"] == "FEDFUNDS 3%"
    assert "workbook" not in model.planning[0]
    patches = [event["program"] for event in events if event["type"] == "patch"]
    assert "FEDFUNDS 3%" in patches[0] and "research_canvas_fred" in patches[1]


@pytest.mark.asyncio
async def test_free_text_matching_workbook_name_still_uses_general_planner():
    model = ResearchCanvasModel({
        "panels": [{"title": "연준 자산", "type": "fred", "series": "WALCL"}],
    })
    seen = []

    async def reader(query):
        seen.append(query.series)
        return {"rows": [{"date": "2026-11-18", "value": 100}], "source": "FRED"}

    events = await custom(
        build_research_canvas_agent(model=model, reader=reader, validator=valid),
        question="글로벌 유동성 대시보드",
    )

    assert len(model.planning) == 1
    assert seen == ["WALCL"]
    assert any(event["type"] == "patch" and "WALCL" in event["program"] for event in events)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("question", "ticker", "interval", "count", "indicator"),
    [
        ("마이크로소프트(MSFT)의 최근 3개월 주가 흐름을 차트로 보여 줘.", "MSFT", "1d", 63, None),
        ("아마존(AMZN)의 지난 1년 주가를 차트로 보여 줘.", "AMZN", "1wk", 52, None),
        ("SPY 최근 52개 완료 주봉의 주가를 캔들 차트로 보여줘.", "SPY", "1wk", 52, None),
        ("NVDA 최근 3개월 주가와 RSI를 보여줘", "NVDA", "1d", 63, "RSI"),
        ("삼성전자(005930.KS)의 최근 60거래일 일봉을 캔들 차트로 보여주고 같은 기간의 MACD(12,26,9)를 별도 패널에 그려 줘.", "005930.KS", "1d", 60, "MACD"),
        ("SPY ETF의 최근 60거래일 일봉 캔들 차트와 같은 기간 14일 ATR을 별도 선 그래프에 표시해 줘.", "SPY", "1d", 60, "ATR"),
        ("SPY의 최근 60거래일 일봉과 14일 ATR을 별도 차트로 보여줘.", "SPY", "1d", 60, "ATR"),
    ],
)
async def test_explicit_market_chart_preserves_symbol_window_and_indicator(
    question, ticker, interval, count, indicator
):
    queries = []
    model = ResearchCanvasModel({"overview_ticker": ticker})

    async def reader(query):
        queries.append(query)
        return {"source": "Yahoo Finance"}

    events = await custom(
        build_research_canvas_agent(model=model, reader=reader, validator=valid),
        question=question,
    )
    patches = [event["program"] for event in events if event["type"] == "patch"]
    assert not model.planning
    assert len(patches) == (2 if indicator else 1)
    assert len(queries) == (2 if indicator and indicator != "RSI" else 1)
    assert all((q.type, q.ticker, q.interval, q.count) == ("price", ticker, interval, count) for q in queries)
    assert queries[0].instances == "[]"
    if indicator == "RSI":
        assert "ResearchCanvasRsi(" in patches[1]
        assert "$rsiPeriod = 14" in patches[1]
    elif indicator:
        config, = json.loads(queries[1].instances)
        assert config["name"] == indicator
        assert config["parameters"] == (
            {"fastperiod": 12, "slowperiod": 26, "signalperiod": 9}
            if indicator == "MACD"
            else {"timeperiod": 14}
        )
        assert "count:$period" in patches[1]
        if indicator == "ATR":
            assert "가격 변동폭" in patches[1]
            assert "Wilder" in patches[1] and "산출용 선행 기간" in patches[1]
            assert "origin.availableHistory - @Count(" in patches[1]
            assert 'Chart("line",' in patches[1]
        else:
            assert "FinancialSeriesChart(" in patches[1]


@pytest.mark.asyncio
async def test_broad_fred_canvas_charts_live_observations_and_synthesizes_reads():
    model = ResearchCanvasModel({
        "synthesize_evidence": True,
        "answer": "Unused impression from before the lookup.",
        "panels": [
            {"type": "fred", "title": "금리", "series": "FEDFUNDS", "fred_display": "chart_and_table"},
            {"type": "fred", "title": "고용", "series": "UNRATE", "fred_display": "chart"},
        ],
    })

    async def reader(query):
        if query.series == "UNRATE":
            raise ResearchCanvasDataError("실업률 조회 실패", 503)
        return {
            "source": "FRED",
            "series": query.series,
            "unit": "Percent",
            "frequency": "monthly",
            "asOf": "2026-10-01",
            "rows": [
                {"date": "2026-09-01", "value": 4.25},
                {"date": "2026-10-01", "value": 4.75},
            ],
        }

    events = await custom(
        build_research_canvas_agent(model=model, reader=reader, validator=valid),
        question="미국 금리와 고용에 대한 리서치 대시보드를 만들어 줘.",
    )

    trend, unemployment, synthesis = [
        event["program"] for event in events if event["type"] == "patch"
    ]
    assert 'Query("research_canvas_fred",{series:"FEDFUNDS"}' in trend
    assert 'Chart("line",' in trend and '.rows,"date",["value"]' in trend
    assert 'Title("관측값 표"' in trend
    assert 'Title("관측값 표"' not in unemployment
    assert "4.75" not in trend
    assert 'researchSummary = RichTextEditor(' in synthesis
    evidence = model.answers[0]["panels"]
    assert evidence[0]["observationSample"]["recentRows"][-1]["value"] == 4.75
    assert evidence[0]["observationSample"]["unit"] == "Percent"
    assert evidence[1]["observationSample"] == {"error": "실업률 조회 실패"}
    answer, done = events[-2:]
    assert done == {"type": "done"}
    assert "FEDFUNDS" in answer["message"] and "차트와 표를 추가했어요" in answer["message"]
    assert "(UNRATE)’ 차트를 추가했어요. 현재 자료를 불러오지 못했어요" in answer["message"]
    assert "‘근거 및 해석’" in answer["message"]
    assert "Unused impression" not in answer["message"]


@pytest.mark.asyncio
async def test_global_liquidity_synthesis_uses_observation_panels_as_well_as_live_reads():
    series = ["WALCL", "ECBASSETSW", "JPNASSETS"]
    base = {"date": "2025-01", **dict.fromkeys(series, 100)}
    latest = {"date": "2025-12", "WALCL": 97.765, "ECBASSETSW": 93.082, "JPNASSETS": 83.886}
    horizon = {"기간": "13주", "시작일": "2025-09-03", "종료일": "2025-12-03", "TGA 기여": 35.872}
    fred_sources = [
        {"id": code, "url": f"https://fred.stlouisfed.org/series/{code}"}
        for code in series
    ]
    model = ResearchCanvasModel({
        "synthesize_evidence": True,
        "panels": [
            {"type": "fred", "title": "미국 M2", "series": "M2SL"},
            {"type": "observation", "title": "연준 순유동성 누적 기여", "observation_id": "us",
             "dataset": "horizons", "category": "기간", "value_fields": ["TGA 기여"]},
            {"type": "observation", "title": "중앙은행 자산의 월별 기준화 비교", "observation_id": "central_banks",
             "category": "date", "value_fields": series, "plot": "line"},
            {"type": "comparison", "title": "단기자금 금리", "observation_ids": ["SOFR", "IORB"],
             "category": "date", "value_fields": ["value"], "plot": "line"},
        ],
    })

    async def investigate(*_args):
        return SimpleNamespace(brief="", observations={
            "us": {
                "tool": "calculate_usd_net_liquidity", "args": {},
                "payload": {"status": "ready", "unit": "Billions of USD", "asOf": "2025-12-03",
                            "horizons": [horizon], "sources": fred_sources[:1]},
            },
            "central_banks": {
                "tool": "compare_monthly_series",
                "args": {"series_ids": series, "months": 12, "aggregation": "last", "transform": "index_100"},
                "payload": {
                    "status": "ready", "asOf": "2025-12", "unit": "기준월=100",
                    "fieldUnits": dict.fromkeys(series, "기준월=100"), "sources": fred_sources,
                    "scopeNote": "첫 공통 월을 100으로 환산",
                    "rows": [base, *[{"date": f"2025-{month:02d}", **dict.fromkeys(series, 99)}
                                    for month in range(2, 12)], latest],
                },
            },
            **{
                code: {
                    "tool": "read_fred_series", "args": {"series": code},
                    "payload": {"status": "ready", "title": code, "unit": "Percent", "asOf": "2025-12-01",
                                "rows": [{"date": "2025-12-01", "value": value}],
                                "sources": [{"id": code, "url": f"https://fred.stlouisfed.org/series/{code}"}]},
                }
                for code, value in [("SOFR", 4.22), ("IORB", 4.15)]
            },
        })

    async def reader(query):
        assert query.series == "M2SL"
        return {"source": "FRED", "sourceUrl": "https://fred.stlouisfed.org/series/M2SL",
                "unit": "Billions of USD", "rows": [{"date": "2025-12-01", "value": 22000}]}

    async def synthesize(messages):
        payload = json.loads(messages[-1].content)
        panels = {panel["title"]: panel for panel in payload["panels"]}
        if "중앙은행 자산의 월별 기준화 비교" not in panels:
            return AIMessage(content="유럽과 일본은 관측값이 없습니다.")
        monthly = panels["중앙은행 자산의 월별 기준화 비교"]["observationSample"]
        assert monthly["asOf"] == "2025-12"
        assert monthly["observationCount"] == 12 and len(monthly["lastRows"]) == 8
        assert monthly["firstRow"] == base and monthly["lastRows"][-1] == latest
        assert monthly["fieldUnits"] == dict.fromkeys(series, "기준월=100")
        assert monthly["sources"] == fred_sources
        assert monthly["scopeNote"] == "첫 공통 월을 100으로 환산"
        us = panels["연준 순유동성 누적 기여"]["observationSample"]
        assert us["dataset"] == "horizons" and us["lastRows"] == [horizon]
        assert us["asOf"] == "2025-12-03" and us["unit"] == "Billions of USD"
        assert panels["미국 M2"]["observationSample"]["recentRows"][-1]["value"] == 22000
        rates = panels["단기자금 금리"]["observationVariants"]
        assert [(rate["sources"][0]["id"], rate["lastRows"][0]["value"]) for rate in rates] == [
            ("SOFR", 4.22), ("IORB", 4.15),
        ]
        return AIMessage(content="2025-12 유로시스템 93.082와 일본은행 83.886 (기준월=100).")

    model.ainvoke = synthesize
    events = await custom(
        build_research_canvas_agent(model=model, researcher=investigate, reader=reader, validator=valid),
        question="글로벌 유동성 대시보드 만들어줘",
    )
    synthesis, = [event["program"] for event in events if event["type"] == "patch"
                  and 'researchSummary = RichTextEditor(' in event["program"]]
    assert "유로시스템 93.082와 일본은행 83.886" in synthesis
    assert "관측값이 없습니다" not in synthesis


@pytest.mark.asyncio
async def test_quarterly_revenue_uses_the_same_sec_facts_in_three_cards():
    async def reader(query):
        assert query.ticker == "AAPL"
        april = {
            "metric": "revenue", "unit": "USD", "value": 25_500_000_000,
            "periodStart": "2025-01-01", "periodEnd": "2025-03-31",
            "fiscalYear": 2026, "fiscalQuarter": "Q2",
            "filed": "2025-04-30", "form": "10-Q",
            "filingUrl": "https://www.sec.gov/Archives/edgar/data/320193/april",
        }
        june = {
            **april, "value": 26_700_000_000,
            "periodStart": "2025-04-01", "periodEnd": "2025-06-30",
            "fiscalYear": None, "fiscalQuarter": None, "filed": "2025-07-30",
            "filingUrl": "https://www.sec.gov/Archives/edgar/data/320193/june",
        }
        annual = {**june, "periodStart": "2024-07-01", "form": "10-K", "value": 999_000_000_000}
        operating = {**june, "metric": "operatingIncome", "value": 888_000_000_000}
        return {"source": "SEC EDGAR", "rows": [annual, operating, june, april]}

    events = await custom(
        build_research_canvas_agent(reader=reader, validator=valid),
        question="AAPL 분기 매출을 표로 보여줘",
    )

    table, chart, source = [event["program"] for event in events if event["type"] == "patch"]
    assert 'Table(["회계 분기", "기간 시작일", "기간 종료일", "매출 (십억 USD)"' in table
    assert '"FY2026 Q2","2025-01-01","2025-03-31",25.5' in table
    assert '"미확인","2025-04-01","2025-06-30",26.7' in table
    assert 'Chart("bar",' in chart
    assert '"date": "2025-03-31", "매출 (십억 USD)": 25.5' in chart
    assert '"date": "2025-06-30", "매출 (십억 USD)": 26.7' in chart
    assert "999" not in table + chart and "888" not in table + chart
    assert "8개 분기 중 SEC 공시에서 2개 분기 확인" in source
    assert "가장 최근 표시 분기의 SEC 공시" in source
    assert "/320193/june" in source
    assert "추이 차트" in events[-2]["message"]
    assert events[-1] == {"type": "done"}


@pytest.mark.asyncio
@pytest.mark.parametrize(("question", "metric", "unit", "value", "expected"), [
    (
        "AAPL의 최근 4개 공시 분기 순이익을 SEC 자료로 표에 정리하고 분기 말과 공시 링크를 보여줘.",
        "netIncome", "USD", 30e9, "30.0",
    ),
    (
        "AAPL의 최근 완료 종가와 SEC에 보고된 최근 4개 연속 분기 희석 EPS를 사용해 TTM PER을 보여줘.",
        "dilutedEps", "USD/shares", 2.25, "TTM PER 산출 불가",
    ),
])
async def test_quarterly_metric_canvas_displays_only_verified_values_and_gaps(question, metric, unit, value, expected):
    async def reader(query):
        assert query.ticker == "AAPL"
        if query.type == "price":
            return {
                "symbol": "AAPL", "currency": "USD", "as_of": "2026-12-01",
                "bars": [{"close": 100.0}], "source_url": "https://finance.yahoo.com/quote/AAPL/history/",
                "auto_adjust": True,
            }
        fact = {
            "metric": metric, "unit": unit, "value": value,
            "periodStart": "2026-04-01", "periodEnd": "2026-06-30",
            "filed": "2026-07-30", "form": "10-Q",
            "filingUrl": "https://www.sec.gov/Archives/edgar/data/320193/april",
        }
        annual = {**fact, "periodStart": "2025-10-01", "periodEnd": "2026-09-30", "form": "10-K", "value": 987}
        prior = {**fact, "periodStart": "2026-01-01", "periodEnd": "2026-03-31", "value": value}
        return {
            "ticker": "AAPL", "rows": [annual, fact, prior],
            "annualFinancials": [
                {"periodEnd": "2026-09-30", "filed": "2026-10-30", "revenue": 1e9, "filingUrl": annual["filingUrl"]},
            ],
        }

    events = await custom(build_research_canvas_agent(reader=reader, validator=valid), question=question)
    (program,) = [event["program"] for event in events if event["type"] == "patch"]
    assert "Table(" in program and expected in program and ",987," not in program
    assert '"2026-09-30","미확보","—", "—"' in program
    assert '"2026-06-30"' in program and '"2026-07-30"' in program and "/320193/april" in program
    if metric == "dilutedEps":
        assert "2026-12-01 · 조정 종가 100.00 USD" in program and "Yahoo Finance 일봉" in program
        assert "44.44배" not in program and "22.22배" not in program

@pytest.mark.asyncio
async def test_monthly_fred_comparison_generates_a_live_query_without_embedded_observations():
    model = ResearchCanvasModel({"panels": [
        {"type": "observation", "title": "금리 공통 기간", "observation_id": "rates",
         "category": "date", "value_fields": ["FEDFUNDS", "DGS10"], "plot": "line"},
        {"type": "observation", "title": "월말 원자료", "observation_id": "rates",
         "dataset": "changes", "category": "date", "value_fields": ["DGS10 마지막 관측일"]},
    ]})

    async def investigate(*_args):
        return SimpleNamespace(brief="", observations={"rates": {
            "tool": "compare_monthly_series",
            "args": {"series_ids": ["FEDFUNDS", "DGS10"], "months": 6, "aggregation": "last"},
            "payload": {
                "status": "ready",
                "rows": [{"date": "2025-08", "FEDFUNDS": 4.19387, "DGS10": 3.71283}],
                "changes": [{"date": "2025-08", "DGS10 마지막 관측일": "2025-08-27"}],
            },
        }})

    events = await custom(
        build_research_canvas_agent(model=model, researcher=investigate, validator=valid),
        question="두 금리의 최근 6개월 월말 관측을 비교해줘.",
    )
    chart, provenance = [event["program"] for event in events if event["type"] == "patch"]

    for program in (chart, provenance):
        assert 'Query("research_canvas_fred_monthly_comparison"' in program
        assert '"series_ids": ["FEDFUNDS", "DGS10"]' in program
        assert '"months": 6, "aggregation": "last", "transform": "levels"' in program
        assert 'Button("데이터 새로고침"' in program and "Action([@Run(" in program
        assert ".asOf" in program and ".sources" in program
        assert "2025-08" not in program
    assert 'Chart("line",' in chart and ".rows" in chart and ".fieldUnits" in chart
    assert "4.19387" not in chart and "3.71283" not in chart
    assert ".changes" in provenance and "DGS10 마지막 관측일" in provenance


@pytest.mark.asyncio
async def test_refresh_returns_verified_coverage_without_replanning_existing_canvas():
    model = ResearchCanvasModel({"explain_canvas": True})

    async def refreshed(*_args):
        return SimpleNamespace(
            brief="공급자 일봉을 다시 확인했습니다.",
            observations={
                "kospi": {
                    "tool": "kospi_drawdowns",
                    "args": {},
                    "payload": {
                        "status": "ready",
                        "source": "Npay 증권",
                        "sourceUrl": "https://stock.naver.com/domestic/index/KOSPI/price",
                        "firstDate": "1990-01-04",
                        "asOf": "2026-11-24",
                        "fetchedAt": "2026-11-25T12:00:00+09:00",
                        "observations": 9515,
                        "unavailableYears": [1988, 1989],
                        "missingDates": ["2007-03-02"],
                        "rows": [{"year": 1997, "drawdownPct": -57.61}],
                    },
                }
            },
        )

    graph = build_research_canvas_agent(model=model, researcher=refreshed, validator=valid)
    events = await custom(graph, question="낙폭 표를 다시 조회해줘.", program=PROGRAM)
    answer = next(event["message"] for event in events if event["type"] == "answer")

    assert len(model.planning) == 1
    assert "1990-01-04" in answer and "2026-11-24" in answer
    assert "1988, 1989" in answer and "2007-03-02" in answer
    assert not any(event["type"] == "patch" for event in events)


@pytest.mark.asyncio
@pytest.mark.parametrize("commit_fails", [False, True])
async def test_saved_draft_turn_uses_checkpoint_and_preserves_revision_on_failure(monkeypatch, commit_fails):
    from langgraph.checkpoint.memory import InMemorySaver

    model = ResearchCanvasModel({})
    graph = build_research_canvas_agent(model=model, validator=valid).builder.compile(
        checkpointer=InMemorySaver()
    )
    config = {"configurable": {"thread_id": "managed-draft"}}
    document = {
        "id": "draft",
        "threadId": "managed-draft",
        "title": "Working draft",
        "ticker": "",
        "program": (
            'root = Col([panel])\n'
            'panel = Card([Text($caption),Table(["drawdown"], observations.rows)])\n'
            '$caption = "DEFAULT"\n'
            'observations = Query("research_canvas_kospi_mdd",{},{rows:[]})'
        ),
        "state": {"$caption": {"value": "SAVED_STATE"}, "$discard": {"other": "unsupported"}},
        "blocks": [{
            "id": "saved",
            "declaration": "panel",
            "title": "Saved panel",
            "layout": {"x": 0, "y": 0, "w": 12, "h": 4},
            "pinned": False,
        }],
        "conversation": [{"id": "first", "question": "Saved question", "status": "complete"}],
    }
    await graph.aupdate_state(
        config, {"canvasDocument": document, "canvasRevision": 3, "result": {"answer": "Old response"}},
        as_node=RESEARCH_CANVAS_COMMIT_NODE,
    )
    commits = []

    async def commit(source, patches, selected_ids, turn):
        assert source == {**document, "conversation": []}
        assert patches == []
        assert selected_ids == ["saved"]
        commits.append(turn)
        if commit_fails:
            raise ValueError("Host rejected the Canvas draft")
        return {**source, "conversation": [*source["conversation"], turn]}

    monkeypatch.setattr(
        "graph.agents.research_canvas_agent.nodes.commit_turn.commit_draft_turn", commit,
    )
    payload = {
        "question": "Explain this panel",
        "contextMode": "answer",
        "selectedIds": ["saved"],
        "program": 'root = Text("FORGED_PROGRAM")',
        "state": {"$caption": "FORGED_STATE"},
        "history": [{"role": "user", "text": "FORGED_HISTORY"}],
        "canvas": [{
            "id": "saved",
            "title": "FORGED_TITLE",
            "statement": "panel",
            "evidence": [{
                "tool": "research_canvas_kospi_mdd",
                "data": {"rows": [{"drawdownPct": -57.61}]},
            }],
        }],
        "turnId": "next",
    }
    with pytest.raises(ValueError, match="최신 작업본"):
        await graph.ainvoke({**payload, "expectedRevision": 2}, config)
    assert not commits
    assert not model.answers

    events = []

    async def invoke():
        async for event in graph.astream(
            {**payload, "expectedRevision": 3}, config, stream_mode="custom",
        ):
            events.append(event)
            if event["type"] == "done":
                assert commits

    responses = []
    token = managed_result_receiver.set(responses.append)
    try:
        if commit_fails:
            with pytest.raises(ValueError, match="작업을 마치지 못했습니다"):
                await invoke()
        else:
            await invoke()
    finally:
        managed_result_receiver.reset(token)
    answer_context = model.answers[0]
    assert answer_context["history"] == [{"role": "user", "text": "Saved question"}]
    assert answer_context["targets"][0]["title"] == "Saved panel"
    assert answer_context["targets"][0]["state"] == {"$caption": "SAVED_STATE"}
    assert answer_context["targets"][0]["displayedEvidence"][0]["data"]["rows"][0]["drawdownPct"] == -57.61
    assert "FORGED" not in json.dumps(answer_context)

    snapshot = (await graph.aget_state(config)).values
    if commit_fails:
        assert all(event["type"] != "done" for event in events)
        assert snapshot["canvasRevision"] == 3
        assert snapshot["canvasDocument"] == document
        assert not snapshot.get("messages")
        assert not snapshot.get("turnMetadata")
        assert responses == []
    else:
        assert events[-1] == {"type": "done"}
        assert snapshot["canvasRevision"] == 4
        assert "conversation" not in snapshot["canvasDocument"]
        assert snapshot["result"] is None
        assert snapshot["question"] is None
        assert [message.id for message in snapshot["messages"]] == ["first:user", "next:user", "next:assistant"]
        assert project_conversation(snapshot) == [*document["conversation"], commits[0]]
        assert snapshot["turnMetadata"]["next"] == {
            field: commits[0][field] for field in ("status", "selectedBlocks", "activities", "inlineChatProgram")
        }
        assert len(responses) == 1
        assert responses[0]["answer"] == commits[0]["answer"]
        assert responses[0]["inlineChatProgram"] == commits[0]["inlineChatProgram"]
        assert next(event["program"] for event in events if event["type"] == "answer") == commits[0]["inlineChatProgram"]
        assert commits[0]["id"] == "next"
        assert commits[0]["status"] == "complete"
        assert commits[0]["selectedBlocks"] == [{"id": "saved", "title": "Saved panel"}]

        with pytest.raises(ValueError, match="이미 완료된"):
            await graph.ainvoke({**payload, "expectedRevision": 4}, config)
        recovered = (await graph.aget_state(config)).values
        assert recovered["canvasRevision"] == 4
        assert recovered["messages"] == snapshot["messages"]
        assert recovered["turnMetadata"] == snapshot["turnMetadata"]


def test_projects_mixed_legacy_and_current_turns_using_only_four_completed_turns_in_history():
    document = {
        "blocks": [],
        "conversation": [
            {"question": "Old turn without an ID", "answerProgram": 'root = Text("Legacy")',
             "answerState": {"$period": 200}, "reasoningSummary": "Older activity"},
            {"id": "1", "question": "Legacy question", "answer": "Legacy answer"},
            {"id": "2", "question": "Question 2", "answer": "Answer 2"},
            {"id": "6", "question": "Old question", "answer": "Old answer", "inlineChatProgram": 'root = Text("Old")'},
        ],
    }
    canonical = [
        {"id": str(index), "question": f"Question {index}", "answer": f"Answer {index}", "status": "complete"}
        for index in [1, 3, 4, 5]
    ]
    canonical[0].update(
        inlineChatProgram='root = Text("Current")', inlineChatState={"$period": 100},
        selectedBlocks=[{"id": "old-removed-block", "title": "Original title"}],
        activities=[{"type": "status", "message": "Current activity"}],
    )
    error_turn = {"id": "6", "question": "Failed question", "status": "failed", "error": "Stopped"}
    values = {
        "canvasDocument": document, "question": "Next question",
        **conversation_channels([*canonical, error_turn]),
    }
    projected = project_conversation(values)
    assert len(projected) == 7
    assert projected[0] == {
        "question": "Old turn without an ID",
        "inlineChatProgram": 'root = Text("Legacy")', "inlineChatState": {"$period": 200},
        "activities": [{"type": "reasoning_summary", "id": "legacy-reasoning-summary", "summary": "Older activity"}],
    }
    assert projected[1] == canonical[0]
    assert projected[3] == error_turn
    migrated = conversation_channels(projected)
    assert project_conversation(migrated) == projected
    assert all(not ({"question", "answer"} & fields.keys()) for fields in migrated["turnMetadata"].values())

    request = _draft_request(values, document)
    assert [entry.model_dump() for entry in request.history] == [
        {"role": role, "text": f"{text} {index}"}
        for index in range(2, 6)
        for role, text in (("user", "Question"), ("assistant", "Answer"))
    ]


@pytest.mark.asyncio
async def test_prose_panel_uses_one_heading_and_preserves_body_formatting():
    model = ResearchCanvasModel({
        "panels": [{"title": "회의 메모", "type": "prose", "visualization": "다음 점검을 정리해 줘."}],
    })

    async def narrative(_messages):
        return AIMessage(content="## 회의 메모\n\n**확인 기준**을 정리합니다.\n- [SEC](https://www.sec.gov/example)")

    model.ainvoke = narrative
    events = await custom(
        build_research_canvas_agent(model=model, validator=valid),
        question="회의 메모를 캔버스에 정리해 줘.",
    )
    patch, = [event for event in events if event["type"] == "patch"]
    parts = statements(patch["program"])
    name = patch["blocks"][0]["statement"]
    assert parts[name] == f'{name} = RichTextEditor(${name}_document,"회의 메모")'
    document = json.loads(parts[f"${name}_document"].split("=", 1)[1])
    assert document["content"] == [
        {"type": "heading", "attrs": {"level": 3}, "content": [{"type": "text", "text": "회의 메모"}]},
        {"type": "paragraph", "content": [
            {"type": "text", "text": "확인 기준", "marks": [{"type": "bold"}]},
            {"type": "text", "text": "을 정리합니다."},
        ]},
        {"type": "paragraph", "content": [
            {"type": "text", "text": "• "},
            {"type": "text", "text": "SEC", "marks": [
                {"type": "link", "attrs": {"href": "https://www.sec.gov/example"}},
            ]},
        ]},
    ]
