"""Connected edit protocol regressions without a live model or backend."""

import asyncio
import json
import time
from copy import deepcopy
from hashlib import sha256
from types import SimpleNamespace

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from graph.agents.research_canvas_agent import workflow
from graph.agents.research_canvas_agent.nodes import commit_turn as commit_node
from graph.agents.research_canvas_agent.nodes import turn_execution
from graph.agents.research_canvas_agent.nodes.conversation import project_conversation
from graph.agents.research_canvas_agent.nodes.deep_research import ResearchResult
from graph.agents.research_canvas_agent.nodes.openui import (
    edit_validation,
    rendering,
)
from graph.agents.research_canvas_agent.schemas import (
    MAX_CANVAS_PROGRAM_LENGTH,
    PanelPlan,
    SecQuery,
)
from graph.identifiers import RESEARCH_CANVAS_COMMIT_NODE
from graph.subgraphs.openui_output.workflow import GeneratedUI


def _document():
    return {
        "id": "recovery-draft",
        "title": "편집 복구",
        "ticker": "",
        "program": (
            'root = Col([annual, notes])\n'
            'annual = Card([Title("연간 근거")])\n'
            'notes = Card([Title("비교 메모")])'
        ),
        "blocks": [
            {
                "id": name, "declaration": name, "title": title, "pinned": False,
                "layout": {"x": 0, "y": y, "w": 24, "h": 4},
            }
            for name, title, y in (("annual", "연간 근거", 0), ("notes", "비교 메모", 4))
        ],
        "conversation": [],
    }


class NoGenerationModel:
    def with_structured_output(self, *_args, **_kwargs):
        pytest.fail("Rejected or layout-only edits must not start an OpenUI generation call")


async def _connected_graph(monkeypatch, orchestrate, document, *, model=None, validator=None, **agent_dependencies):
    commits = []

    async def commit(source, patches, selected_ids, turn):
        assert patches == []
        assert selected_ids == []
        commits.append(deepcopy(source))
        return {**source, "conversation": [*source["conversation"], turn]}

    monkeypatch.setattr(commit_node, "commit_draft_turn", commit)
    graph = workflow.build_research_canvas_agent(
        model=model or NoGenerationModel(), validator=validator, canvas_agent=orchestrate, **agent_dependencies,
    ).builder.compile(checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": "edit-recovery"}}
    await graph.aupdate_state(
        config, {"canvasDocument": document, "canvasRevision": 1}, as_node=RESEARCH_CANVAS_COMMIT_NODE,
    )
    payload = {
        "question": "분기 공시를 추가해 주세요.", "selectedIds": [], "contextMode": "auto",
        "expectedRevision": 1, "turnId": "edit-recovery-turn",
    }
    return graph, config, payload, commits


@pytest.mark.asyncio
@pytest.mark.parametrize("identical", [True, False], ids=["exact-repeat", "different-batch"])
async def test_parallel_repeat_keeps_first_staged_candidate_and_commits_once(monkeypatch, identical):
    document = _document()
    original = deepcopy(document)
    candidate = {
        **document,
        "program": document["program"].replace("[annual, notes]", "[notes, annual]"),
        "blocks": list(reversed(document["blocks"])),
    }
    move = {"kind": "move", "blockId": "annual", "direction": "down"}
    competing_edit = move if identical else {"kind": "delete", "blockIds": ["notes"]}
    entered = asyncio.Event()
    resume = asyncio.Event()
    calls = []

    async def stage(source, edits, selected_ids):
        calls.append(edits)
        assert source == document and edits == [move] and selected_ids == ["annual"]
        entered.set()
        await resume.wait()
        return candidate

    async def orchestrate(*_args, stage_canvas_edit, **_kwargs):
        async with asyncio.TaskGroup() as group:
            first = group.create_task(stage_canvas_edit([move], {}))
            await entered.wait()
            duplicate = group.create_task(stage_canvas_edit([competing_edit], {}))
            await asyncio.sleep(0)
            resume.set()
        assert first.result()["status"] == "staged"
        if identical:
            assert duplicate.result()["status"] == "staged"
            assert duplicate.result()["alreadyStaged"] is True
            assert duplicate.result()["operations"] == first.result()["operations"]
        else:
            assert duplicate.result()["status"] == "rejected"
            assert duplicate.result()["code"] == "edit_already_staged"
            assert duplicate.result()["retryable"] is False
            assert duplicate.result()["preservedStaged"] is True
        return ResearchResult("연간 근거를 이동했습니다.", {})

    monkeypatch.setattr(turn_execution, "stage_draft_edits", stage)
    graph, config, payload, commits = await _connected_graph(monkeypatch, orchestrate, document)
    result = await graph.ainvoke(payload, config)
    assert calls == [[move]]
    assert commits == [candidate]
    assert result["canvasRevision"] == 2
    assert result["canvasDocument"]["program"] == candidate["program"]
    conversation = project_conversation(result)
    assert len(conversation) == 1
    if not identical:
        assert "먼저 검증한 편집만 저장했습니다" in conversation[0]["answer"]
        assert "이후의 별도 편집은 적용하지 않았습니다" in conversation[0]["answer"]
    assert document == original


@pytest.mark.asyncio
@pytest.mark.parametrize("operation", [
    {"kind": "update", "blockIds": ["missing"], "instruction": "근거를 변경합니다."},
    {"kind": "create", "instruction": "근거를 추가합니다.", "observationIds": ["missing"]},
    {"kind": "create", "instruction": "채팅과 카드 안에 동시에 추가합니다.", "destination": "inline",
     "placement": {"anchorId": "annual", "position": "inside"}},
], ids=["unknown-target", "unknown-observation", "invalid-inline-placement"])
async def test_invalid_edit_is_not_retryable_and_keeps_existing_canvas(monkeypatch, operation):
    document = _document()
    events = []

    async def unexpected_stage(*_args, **_kwargs):
        pytest.fail("Invalid scope or missing evidence must reject before staging")

    async def orchestrate(*_args, stage_canvas_edit, **_kwargs):
        result = await stage_canvas_edit([operation], {})
        assert result["status"] == "rejected"
        assert result["retryable"] is False
        assert isinstance(result["code"], str) and result["code"]
        assert result.get("message")
        events.append(result)
        return ResearchResult("요청을 확인했습니다.", {})

    monkeypatch.setattr(turn_execution, "stage_draft_edits", unexpected_stage)
    graph, config, payload, commits = await _connected_graph(monkeypatch, orchestrate, document)
    result = await graph.ainvoke(payload, config)
    assert len(events) == 1
    assert all(source == document for source in commits)
    assert result["canvasDocument"]["blocks"] == document["blocks"]
    assert result["canvasDocument"]["program"] == document["program"]
    assert "적용하지 못했습니다" in project_conversation(result)[-1]["answer"]


@pytest.mark.asyncio
async def test_exhausted_edit_budget_stops_before_model_or_staging(monkeypatch):
    document = _document()
    operation = {"kind": "create", "instruction": "분기 근거를 만들어 주세요."}

    async def unexpected_stage(*_args, **_kwargs):
        pytest.fail("An exhausted edit must not stage canvas changes")

    async def orchestrate(*_args, stage_canvas_edit, **_kwargs):
        token = edit_validation.edit_deadline.set(time.monotonic() - 1)
        try:
            result = await stage_canvas_edit([operation], {})
        finally:
            edit_validation.edit_deadline.reset(token)
        assert result["status"] == "rejected"
        assert result["code"] == "budget_exhausted"
        assert result["retryable"] is False
        return ResearchResult("요청을 확인했습니다.", {})

    monkeypatch.setattr(turn_execution, "stage_draft_edits", unexpected_stage)
    graph, config, payload, commits = await _connected_graph(monkeypatch, orchestrate, document)
    result = await graph.ainvoke(payload, config)
    assert all(source == document for source in commits)
    assert result["canvasDocument"]["program"] == document["program"]
    assert result["canvasDocument"]["blocks"] == document["blocks"]


@pytest.mark.asyncio
@pytest.mark.parametrize("panel_type", ["prose", "valuation"])
async def test_prose_generation_receives_only_observations_selected_for_the_edit(monkeypatch, panel_type):
    source = "https://www.sec.gov/Archives/edgar/data/example.htm"
    observed = {
        "tool": "read_company_filings",
        "args": {"ticker": "AAPL", "revenue_quarters": 4},
        "payload": {
            "status": "ready", "unit": "USD", "asOf": "2026-03-28",
            "requestedCount": 4, "missingCount": 3, "sourceUrl": source,
            "rows": [{"periodEnd": "2026-03-28", "value": 111184000000}],
        },
    }

    selected = {"filing": observed}
    if panel_type == "valuation":
        observed["tool"] = "read_sec_quarters"
        observed["payload"].update(ticker="AAPL", metric="dilutedEps", through="2026-03-28")
        selected["price"] = {
            "tool": "read_market_closes",
            "args": {"ticker": "AAPL", "auto_adjust": False},
            "payload": {"ticker": "AAPL", "asOf": "2026-03-28", "autoAdjust": False, "rows": [{"close": 350}]},
        }

    class Model:
        def with_structured_output(self, *_args, **_kwargs):
            async def plan(_messages):
                return {"panels": [{"type": panel_type, "title": "분기 자료의 범위", "ticker": "AAPL"}]}

            return SimpleNamespace(ainvoke=plan)

        async def ainvoke(self, messages):
            content = json.loads(messages[-1].text)
            assert set(content["observations"]) == selected.keys()
            evidence = content["observations"]["filing"]
            assert evidence["sourceUrl"] == source
            assert evidence["lastRows"] == observed["payload"]["rows"]
            assert evidence["requestedCount"] == 4 and evidence["missingCount"] == 3
            return SimpleNamespace(text="요청한 네 분기 중 한 분기를 확인했습니다.")

    async def read(query):
        pytest.fail(f"An edit with matching observations must not issue another data lookup: {query}")

    async def validate(_program):
        return []

    async def stage(source, edits, _selected_ids):
        assert edits[0]["kind"] == "create"
        return source

    async def orchestrate(*_args, stage_canvas_edit, **_kwargs):
        result = await stage_canvas_edit(
            [{"kind": "create", "instruction": "조회 범위를 설명해 주세요.", "observationIds": list(selected)}],
            {**selected, "irrelevant": observed},
        )
        assert result["status"] == "staged"
        return ResearchResult("범위를 정리했습니다.", {})

    monkeypatch.setattr(turn_execution, "stage_draft_edits", stage)
    graph, config, payload, _ = await _connected_graph(
        monkeypatch, orchestrate, _document(), model=Model(), validator=validate, reader=read,
    )
    await graph.ainvoke(payload, config)


@pytest.mark.asyncio
async def test_full_validation_repairs_once_then_previews_and_commits_only_fixed_candidate(monkeypatch):
    document = _document()
    invalid = "BAD_CANDIDATE"
    fixed = "검증된 분기 근거"
    error = "Unknown property on new quarterly content"
    invalid_candidates = []
    repair_contexts = []
    stages = []
    previews = []

    class Model:
        def with_structured_output(self, schema, **_kwargs):
            async def invoke(messages):
                if schema is not GeneratedUI:
                    return {"panels": [{"type": "visual", "title": "분기 매출"}]}
                context = json.loads(messages[-1].content)
                repair_contexts.append(context)
                assert context["parserErrors"] == [error]
                assert context["candidateHash"] == sha256(invalid_candidates[0].encode()).hexdigest()
                return {"program": "\n".join(
                    declaration.replace(invalid, fixed)
                    for declaration in context["invalidNewDeclarations"].values()
                )}

            return SimpleNamespace(ainvoke=invoke)

    async def check(program):
        if invalid in program:
            assert "annual = Card(" in program
            invalid_candidates.append(program)
            return [error]
        return []

    async def visual(name, *_args, **_kwargs):
        return [f'{name}_content = Text("{invalid}")']

    async def stage(source, edits, selected_ids):
        assert source == document and selected_ids == []
        assert len(edits) == 1 and edits[0]["kind"] == "create"
        patch, = edits[0]["patches"]
        assert fixed in patch["program"] and invalid not in patch["program"]
        stages.append(patch)
        return {**source, "program": patch["program"] + "\n" + "\n".join(source["program"].splitlines()[1:])}

    async def orchestrate(*_args, stage_canvas_edit, **_kwargs):
        result = await stage_canvas_edit([{"kind": "create", "instruction": "분기 매출 카드를 추가합니다."}], {})
        assert result["status"] == "staged"
        return ResearchResult("분기 매출을 추가했습니다.", {})

    monkeypatch.delenv("RESEARCH_CANVAS_DIAGNOSTICS_DIR", raising=False)
    monkeypatch.setattr(turn_execution, "_visual_program", visual)
    monkeypatch.setattr(turn_execution, "stage_draft_edits", stage)
    graph, config, payload, commits = await _connected_graph(
        monkeypatch, orchestrate, document, model=Model(), validator=check,
    )
    async for event in graph.astream(payload, config, stream_mode="custom"):
        if event["type"] == "patch":
            previews.append(event)

    assert len(invalid_candidates) == len(repair_contexts) == len(stages) == len(commits) == 1
    assert previews == stages
    assert invalid not in commits[0]["program"] and fixed in commits[0]["program"]
    assert 'annual = Card([Title("연간 근거")])' in commits[0]["program"]
    assert (await graph.aget_state(config)).values["canvasRevision"] == 2



@pytest.mark.asyncio
@pytest.mark.parametrize("issuer_binding,with_quarters", [(False, True), (True, True), (True, False)])
async def test_quarter_creation_keeps_sec_issuer_separate_from_price_state(monkeypatch, issuer_binding, with_quarters):
    document = {**_document(), "ticker": "NVDA", "state": {"$ticker": "AAPL"}}
    document["program"] += '\n$ticker = "NVDA"'
    if issuer_binding:
        document["program"] += '\n$issuer = "NVDA"'
    operation = {"kind": "create", "instruction": "NVIDIA 사업부별 단일 분기 공시를 추가해 주세요."}
    panel = {"type": "visual", "data_source": "sec", "ticker": "NVDA", "title": "NVIDIA 사업부별 분기 매출"}
    queries = []
    visual_calls = []
    stages = []

    class Model:
        def with_structured_output(self, schema, **_kwargs):
            assert schema is not GeneratedUI

            async def invoke(_messages):
                return {"panels": [panel]}

            return SimpleNamespace(ainvoke=invoke)

    async def read(query):
        queries.append(query)
        assert query == SecQuery(ticker="NVDA")
        quarters = [{
            "periodStart": "2026-04-27", "periodEnd": "2026-07-26",
            "member": "GraphicsSegmentMember", "label": "Graphics", "value": 7922000000,
        }] if with_quarters else []
        return {"ticker": "NVDA", "rows": [], "quarterlySegments": quarters}

    async def check(_program):
        return []

    async def visual(name, _panel, _instruction, _query, data_name, _data_lines, evidence, **_kwargs):
        visual_calls.append(evidence)
        assert evidence["quarterlySegments"][0]["value"] == 7922000000
        return [f'{name}_content = Table(["사업부"],@Each({data_name}.quarterlySegments,"row",[row.label]))']

    async def stage(source, edits, selected_ids):
        assert source == document and selected_ids == []
        patch, = edits[0]["patches"]
        stages.append(patch)
        return {
            **source, "program": patch["program"] + "\n" + "\n".join(source["program"].splitlines()[1:]),
        }

    async def orchestrate(*_args, stage_canvas_edit, **_kwargs):
        result = await stage_canvas_edit([operation], {})
        if with_quarters:
            assert result["status"] == "staged"
        else:
            assert result["status"] == "rejected"
            assert result["code"] == "data_unavailable"
            assert result["retryable"] is False
        return ResearchResult("분기 근거를 확인했습니다.", {})

    monkeypatch.delenv("RESEARCH_CANVAS_DIAGNOSTICS_DIR", raising=False)
    monkeypatch.setattr(turn_execution, "_visual_program", visual)
    monkeypatch.setattr(turn_execution, "stage_draft_edits", stage)
    graph, config, payload, commits = await _connected_graph(
        monkeypatch, orchestrate, document, model=Model(), validator=check, reader=read,
    )
    result = await graph.ainvoke(payload, config)
    assert len(queries) == 1
    assert result["canvasDocument"]["state"] == {"$ticker": "AAPL"}
    if with_quarters:
        assert len(stages) == len(visual_calls) == len(commits) == 1
        program = stages[0]["program"]
        issuer = "$issuer" if issuer_binding else '"NVDA"'
        assert f'Query("research_canvas_sec",{{ticker:{issuer}}}' in program
        assert "quarterlySegments" in program and "ticker:$ticker" not in program
    else:
        assert stages == visual_calls == []
        assert result["canvasDocument"]["program"] == document["program"]


@pytest.mark.asyncio
@pytest.mark.parametrize("field", ["annualSegments", "segments", "quarterlySegments"])
async def test_quarter_visual_requires_quarterly_values_and_uses_same_dataset_in_fallback(monkeypatch, field):
    errors_seen = []

    async def compose(*_args, validator, **_kwargs):
        proposal = f'root = Col([content])\ncontent = Table(["사업부"], @Each(data.{field}, "row", [row.label]))'
        errors = await validator(proposal)
        errors_seen.extend(errors)
        if errors:
            raise ValueError("Visual proposal was rejected")
        return proposal

    async def check(_program):
        return []

    monkeypatch.setattr(rendering, "_compose_ui", compose)
    result = await rendering._visual_program(
        "quarter", PanelPlan(type="visual", data_source="sec", title="사업부별 분기 매출"),
        "분기 사업부 매출을 비교해 주세요.", SecQuery(ticker="NVDA"), "data", [], {},
        model=NoGenerationModel(), check=check,
    )
    assert ".quarterlySegments" in "\n".join(result)
    if field == "quarterlySegments":
        assert not errors_seen
    else:
        assert errors_seen == [
            "Bind single-quarter business-segment values to data.quarterlySegments, not annualSegments or latest-only segments."
        ]
        assert '십억 USD' in "\n".join(result)


@pytest.mark.asyncio
@pytest.mark.parametrize("query_reference", ["ratesData", None, "missingQuery"])
async def test_create_nested_rates_table_reuses_single_existing_query(monkeypatch, query_reference):
    document = _document()
    document["program"] = document["program"].replace(
        'annual = Card([Title("연간 근거")])', 'annual = Card([Title("금리 부모"), Chart("line", ratesData.rows, "date")])',
    ) + '\n$rateSeries = "FEDFUNDS"\nratesData = Query("research_canvas_fred",{series:$rateSeries},{rows:[]})'
    operation = {
        "kind": "create", "instruction": "ratesData Query를 참조하는 최신 3개월 관측값 표를 추가해 주세요.",
        "placement": {"anchorId": "annual", "position": "inside"},
    }
    reads = []
    staged = []

    class Model:
        def with_structured_output(self, schema, **_kwargs):
            assert schema is not GeneratedUI, "A reused FRED table does not need prose generation"

            async def invoke(messages):
                context = json.loads(messages[-1].content)
                assert context["existingQueries"] == {"ratesData": {"type": "fred", "series": "FEDFUNDS"}}
                return {"panels": [{
                    "type": "visual", "title": "최근 금리 요약 표", "query_ref": query_reference,
                }]}

            return SimpleNamespace(ainvoke=invoke)

    async def read(query):
        reads.append(query.model_dump())
        return {"rows": [{"date": "2026-07-01", "value": 4.2}], "unit": "Percent"}

    async def check(program):
        assert program.count('Query("research_canvas_fred"') == 1
        assert "Table(" in program and '@Sort(ratesData.rows,"date"),-3' in program
        return []

    async def stage(source, edits, target_ids):
        assert source == document and target_ids == []
        edit, = edits
        assert edit["placement"] == {"targetId": "annual", "position": "inside"}
        patch, = edit["patches"]
        assert "Table(" in patch["program"]
        assert "@Run(ratesData)" in patch["program"]
        assert "ratesData = " not in patch["program"] and "Query(" not in patch["program"]
        staged.append(patch)
        return {**source, "program": patch["program"] + "\n" + "\n".join(source["program"].splitlines()[1:])}

    async def orchestrate(*_args, stage_canvas_edit, **_kwargs):
        result = await stage_canvas_edit([operation], {})
        if query_reference == "missingQuery":
            assert result["status"] == "rejected"
            assert result["code"] == "invalid_query_reference" and result["retryable"] is False
        else:
            assert result["status"] == "staged"
        return ResearchResult("요청을 확인했습니다.", {})

    monkeypatch.setattr(turn_execution, "stage_draft_edits", stage)
    graph, config, payload, commits = await _connected_graph(
        monkeypatch, orchestrate, document, model=Model(), validator=check, reader=read,
    )
    result = await graph.ainvoke(payload, config)
    if query_reference == "missingQuery":
        assert reads == staged == []
        assert result["canvasDocument"]["program"] == document["program"]
    else:
        assert reads == [{"type": "fred", "series": "FEDFUNDS"}]
        assert len(staged) == len(commits) == 1
        assert result["canvasDocument"]["program"].count('Query("research_canvas_fred"') == 1


@pytest.mark.asyncio
async def test_full_program_length_limit_stops_update_after_one_model_attempt(monkeypatch):
    document = _document()
    padding = MAX_CANVAS_PROGRAM_LENGTH - len(document["program"]) - 16
    document["program"] = document["program"].replace("연간 근거", "x" * (padding + len("연간 근거")))
    before = deepcopy(document)
    attempts = []

    class OversizedUpdateModel:
        def with_structured_output(self, schema, **_kwargs):
            assert schema is GeneratedUI
            return self

        async def ainvoke(self, messages):
            attempts.append(messages)
            return {"program": 'notes = Card([Title("비교 메모"),Text("' + "y" * 100 + '")])'}

    async def orchestrate(*_args, stage_canvas_edit, **_kwargs):
        result = await stage_canvas_edit([
            {"kind": "update", "blockIds": ["notes"], "instruction": "비교 메모 설명을 덧붙여 주세요."},
        ], {})
        assert result["status"] == "rejected"
        assert result["code"] == "program_length_limit"
        assert result["retryable"] is False
        assert result["diagnostics"]["charCount"] > MAX_CANVAS_PROGRAM_LENGTH
        return ResearchResult("요청을 확인했습니다.", {})

    async def unexpected_validator(_program):
        pytest.fail("The over-limit candidate must reject before calling the Host validator")

    async def unexpected_stage(*_args, **_kwargs):
        pytest.fail("The over-limit candidate must not stage canvas changes")

    monkeypatch.setattr(turn_execution, "stage_draft_edits", unexpected_stage)
    graph, config, payload, commits = await _connected_graph(
        monkeypatch, orchestrate, document, model=OversizedUpdateModel(), validator=unexpected_validator,
    )
    result = await graph.ainvoke(payload, config)
    assert len(attempts) == 1
    assert commits == [before]
    assert document == before
    assert result["canvasDocument"]["program"] == before["program"]
    assert result["canvasDocument"]["blocks"] == before["blocks"]

@pytest.mark.asyncio
async def test_rich_text_edit_uses_saved_document_and_stages_only_the_target_binding(monkeypatch):
    from graph.agents.research_canvas_agent.nodes.openui.rich_text import (
        RichTextEdit,
        rich_text_block,
        rich_text_document,
    )

    note_binding, note = rich_text_block("notes", "비교 메모", "생성된 문장")
    annual_binding, annual = rich_text_block("annual", "연간 근거", "다른 블록")
    note_declaration = f"notes = {note}"
    saved = rich_text_document("사용자가 추가한 확인 기준과 반복되는 긴 설명")
    revised = rich_text_document("사용자가 추가한 확인 기준")
    other = rich_text_document("유지할 사용자 메모")
    document = {
        **_document(),
        "program": "\n".join([
            "root = Col([annual, notes])", annual_binding, note_binding,
            f"annual = {annual}", note_declaration,
        ]),
        "state": {"$notes_document": saved, "$annual_document": other},
    }
    attempts = []

    class Model:
        def with_structured_output(self, schema, **_kwargs):
            assert schema is RichTextEdit

            async def invoke(messages):
                context = json.loads(messages[-1].content)
                attempts.append(context)
                if len(attempts) == 1:
                    assert context["richTextState"] == {"$notes_document": saved}
                    assert context["editableRichTextBindings"] == ["$notes_document"]
                    return {"program": note_declaration, "richTextChanges": [{
                        "binding": "$annual_document", "document": revised,
                    }]}
                assert "대상 편집기" in context["error"]
                return {"program": note_declaration, "richTextChanges": [{
                    "binding": "$notes_document", "document": revised,
                }]}

            return SimpleNamespace(ainvoke=invoke)

    async def stage(source, edits, selected_ids):
        assert selected_ids == ["notes"]
        assert edits == [{"kind": "update", "patches": [{
            "type": "patch", "program": note_declaration, "selectedIds": ["notes"],
            "state": {"$notes_document": revised},
        }]}]
        return {**source, "state": {**source["state"], **edits[0]["patches"][0]["state"]}}

    async def orchestrate(*_args, stage_canvas_edit, **_kwargs):
        result = await stage_canvas_edit([{
            "kind": "update", "blockIds": ["notes"], "instruction": "반복되는 설명을 줄여줘.",
        }], {})
        assert result["status"] == "staged"
        return ResearchResult("비교 메모를 줄였습니다.", {})

    async def check(program):
        assert program == document["program"]
        return []

    monkeypatch.setattr(turn_execution, "stage_draft_edits", stage)
    graph, config, payload, commits = await _connected_graph(
        monkeypatch, orchestrate, document, model=Model(), validator=check,
    )
    await graph.ainvoke({**payload, "question": "비교 메모를 줄여줘."}, config)
    assert len(attempts) == 2
    assert commits[0]["program"] == document["program"]
    assert commits[0]["state"] == {"$notes_document": revised, "$annual_document": other}
    assert (await graph.aget_state(config)).values["canvasRevision"] == 2


@pytest.mark.asyncio
async def test_summary_timeout_after_validated_candidate_returns_recomputed_values_and_commits_once(monkeypatch):
    from typing import cast

    from langchain_core.runnables import RunnableConfig

    from graph.agents.research_canvas_agent.state import ResearchCanvasInput

    document = _document()
    document["program"] = (
        'root = Col([annual, notes])\n'
        'annual = Card([Title("연간 근거"), model_valuationData])\n'
        'notes = Card([Title("비교 메모")])\n'
        'model_valuationData = Query("research_canvas_valuation",{method:"fcff_dcf",currency:"USD",'
        'fcff:100,net_debt:20,shares:10,discount_pct:10,growth_pct:0,terminal_growth_pct:0,price:90},{})'
    )
    revised = {
        **document,
        "program": document["program"].replace("fcff:100,net_debt:20","fcff:120,net_debt:40"),
    }
    operations = [{"kind": "move", "blockId": "annual", "direction": "down"}]
    stages = []

    async def stage(source, updates, *_):
        assert source == document and updates == operations
        stages.append(updates)
        return revised

    async def orchestrate(*_args, stage_canvas_edit, **_kwargs):
        assert (await stage_canvas_edit(operations, {}))["status"] == "staged"
        # The generic loop result renders from the staged document, not leaked tool prose.
        return ResearchResult("일반 실행 한도", {}, summary_pending=True)

    monkeypatch.setattr(turn_execution, "stage_draft_edits", stage)
    graph, config, payload, commits = await _connected_graph(monkeypatch, orchestrate, document)
    result = await graph.ainvoke(cast(ResearchCanvasInput, payload), cast(RunnableConfig, config))
    answer = project_conversation(result)[-1]["answer"]
    assert result["canvasRevision"] == 2 and stages == [operations] and commits == [revised]
    assert "검증한 캔버스 변경" in answer and "일반 실행 한도" not in answer
    assert "순부채 20 → 40 USD" in answer and "기준 연간 FCFF 100 → 120 USD" in answer
    assert "116.00 USD/주" in answer and "94.00 USD" in answer
    assert "최종 해석은 완료하지 못했습니다" in answer
