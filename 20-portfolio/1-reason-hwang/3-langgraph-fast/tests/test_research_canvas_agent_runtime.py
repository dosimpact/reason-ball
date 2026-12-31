import json

import pytest
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from graph.agents.research_canvas_agent.nodes import turn_execution
from graph.agents.research_canvas_agent.nodes.agent_runtime import (
    _CLI_PROMPT,
    selected_agent_runtime,
)
from graph.agents.research_canvas_agent.nodes.deep_research import research_brief
from graph.agents.research_canvas_agent.tools.editing.agent_edit_input import (
    AgentEditInput,
)
from graph.agents.research_canvas_agent.workflow import (
    build_research_canvas_agent,
)
from infrastructure.llm import agy_acp, codex_cli


def test_runtime_setting_is_explicit(monkeypatch):
    monkeypatch.delenv("RESEARCH_CANVAS_AGENT_RUNTIME", raising=False)
    assert selected_agent_runtime() is None
    for value in ["codex-cli", "agy-acp"]:
        monkeypatch.setenv("RESEARCH_CANVAS_AGENT_RUNTIME", value)
        assert selected_agent_runtime() == value
    monkeypatch.setenv("RESEARCH_CANVAS_AGENT_RUNTIME", "unknown")
    with pytest.raises(ValueError, match="RESEARCH_CANVAS_AGENT_RUNTIME"):
        selected_agent_runtime()


@pytest.mark.asyncio
@pytest.mark.parametrize(("mode", "module", "entrypoint"), [
    ("codex-cli", codex_cli, "run_codex_cli"),
    ("agy-acp", agy_acp, "run_agy_acp"),
])
async def test_graph_runs_selected_agent_with_real_mcp_and_stages_evidence(monkeypatch, mode, module, entrypoint):
    monkeypatch.setenv("RESEARCH_CANVAS_AGENT_RUNTIME", mode)

    def forbid_legacy_model():
        pytest.fail("CLI mode attempted to create a legacy model")

    monkeypatch.setattr(turn_execution.ModelSettings, "from_env", forbid_legacy_model)

    async def run(request):
        assert "가격 조회" in request.prompt
        async with (
            streamable_http_client(request.endpoint.url) as (read, write, _),
            ClientSession(read, write) as session,
        ):
            await session.initialize()
            catalog = await session.call_tool("canvas_prompt_catalog", {"action": "list"})
            assert not catalog.isError
            assert {"type": "directory", "path": "filings"} in json.loads(catalog.content[0].text)["entries"]
            closing = await session.call_tool("read_market_closes", {"ticker": "NVDA"})
            assert not closing.isError, closing.content
            evidence = json.loads(closing.content[0].text)
            edit = await session.call_tool("edit_canvas", {"operations": [{
                "kind": "create", "instruction": "가격 조회 결과 표", "observationIds": [evidence["observationId"]],
                "panels": [{"type": "observation", "title": "종가 근거", "observation_id": evidence["observationId"],
                            "plot": "table", "category": "date", "value_fields": ["close"]}],
            }]})
            assert not edit.isError, edit.content
            assert json.loads(edit.content[0].text)["status"] == "staged"
        return "종가 123.45 USD"

    async def reader(query):
        assert query.ticker == "NVDA"
        return {"currency": "USD", "source": "test prices", "bars": [{"time": "2026-12-01", "close": 123.45}]}

    async def stage(document, edits, ids):
        assert edits[0]["kind"] == "create"
        patch = edits[0]["patches"][0]
        assert "123.45" in patch["program"]
        return {**document, "program": patch["program"], "blocks": [{"id": "new"}]}

    async def validate(program):
        assert "123.45" in program
        return []

    monkeypatch.setattr(module, entrypoint, run)
    monkeypatch.setattr(turn_execution, "stage_draft_edits", stage)
    graph = build_research_canvas_agent(canvas_agent=research_brief, reader=reader, validator=validate)
    events = [item async for item in graph.astream(
        {"question": "가격 조회 결과를 표로 표시"}, stream_mode=["custom", "values"],
    )]
    label = "Codex CLI" if mode == "codex-cli" else "Antigravity ACP"
    assert any(channel == "custom" and event.get("message", "").startswith(label) for channel, event in events)
    output = next(value for channel, value in reversed(events) if channel == "values")
    assert output["result"]["answer"] == "종가 123.45 USD"
    assert "123.45" in output["result"]["patches"][0]["program"]


def test_documented_runtime_price_edit_matches_tool_schema():
    example = _CLI_PROMPT.split("```json\n", 1)[1].split("\n```", 1)[0]
    edit = AgentEditInput.model_validate_json(example)
    price, rsi = edit.operations[0].panels
    assert price.query("NVDA").count == rsi.query("NVDA").count == 63
    indicator, = json.loads(rsi.query("NVDA").instances)
    assert indicator["parameters"]["timeperiod"] == 14


@pytest.mark.asyncio
async def test_answer_only_agent_can_render_inline_but_cannot_mutate_a_draft(monkeypatch):
    monkeypatch.setenv("RESEARCH_CANVAS_AGENT_RUNTIME", "agy-acp")

    async def run(request):
        assert '"answerOnly": true' in request.prompt
        context = next(json.loads(line) for line in request.prompt.splitlines() if line.startswith('{"question":'))
        references = context["canvas"]["references"]
        assert len(references) == 1 and "원래 내용" in references[0]["program"]
        async with (
            streamable_http_client(request.endpoint.url) as (read, write, _),
            ClientSession(read, write) as session,
        ):
            await session.initialize()
            panels = [{"type": "prose", "title": "조건", "visualization": "고정된 가정"}]
            requested = {"kind": "create", "panels": panels}
            rejected = await session.call_tool("edit_canvas", {"operations": [requested]})
            assert json.loads(rejected.content[0].text)["code"] == "answer_only"
            inline = {**requested, "destination": "inline"}
            accepted = await session.call_tool("edit_canvas", {"operations": [inline]})
            assert json.loads(accepted.content[0].text)["destination"] == "inline"
        return "채팅에 표시했습니다."

    async def validate(program):
        return []

    async def reject_mutation(*args):
        pytest.fail("Answer-only mode attempted to stage a draft mutation")

    monkeypatch.setattr(agy_acp, "run_agy_acp", run)
    monkeypatch.setattr(turn_execution, "stage_draft_edits", reject_mutation)
    graph = build_research_canvas_agent(canvas_agent=research_brief, validator=validate)
    output = await graph.ainvoke({
        "question": "채팅에 설명해 줘", "contextMode": "answer", "selectedIds": ["note"],
        "blocks": [{"id": "note", "title": "메모", "program": 'root = Text("원래 내용")'}],
        "canvas": [{"id": "note", "title": "메모"}],
    })
    assert output["result"]["patches"] == []
    assert "고정된 가정" in output["result"]["inlineChatProgram"]


@pytest.mark.asyncio
async def test_stateless_turn_emits_all_applicable_patches():
    from graph.agents.research_canvas_agent.nodes.edit_batch import (
        stage_edit_batch,
    )

    async def generate(operation, candidate, sources, evidence, rendered_prices):
        return {"patches": [operation["instruction"]]}

    async def validate(candidate, edits, selected):
        return candidate

    operations = [{"kind": "create", "instruction": title} for title in ["첫 블록", "둘째 블록"]]
    document = {"blocks": [{"id": "first"}]}
    options = {"generate": generate, "validate": validate, "turn_id": None, "patches_only": True}
    batch = await stage_edit_batch(document, operations, {}, **options)
    assert batch.preview == ["첫 블록", "둘째 블록"]
    with pytest.raises(ValueError, match="저장된 캔버스"):
        await stage_edit_batch(document, [{"kind": "delete", "blockIds": ["first"]}], {}, **options)


@pytest.mark.asyncio
async def test_agent_edit_rejects_missing_observation_and_empty_comparison(monkeypatch):
    monkeypatch.setenv("RESEARCH_CANVAS_AGENT_RUNTIME", "agy-acp")

    async def run(request):
        async with (
            streamable_http_client(request.endpoint.url) as (read, write, _),
            ClientSession(read, write) as session,
        ):
            await session.initialize()
            missing_obs = await session.call_tool("edit_canvas", {
                "operations": [{
                    "kind": "create",
                    "instruction": "비교표 추가",
                    "panels": [{
                        "type": "observation",
                        "title": "누락된 관측값",
                        "observation_id": "missing_obs",
                        "dataset": "rows",
                        "plot": "table",
                    }],
                }],
            })
            missing_payload = json.loads(missing_obs.content[0].text)
            assert missing_payload["status"] == "rejected"
            assert missing_payload["retryable"] is True
            assert "observation 패널에 유효한 observation_id" in missing_payload["message"]

            empty_cmp = await session.call_tool("edit_canvas", {
                "operations": [{
                    "kind": "create",
                    "instruction": "비교표 추가",
                    "panels": [{
                        "type": "comparison",
                        "title": "빈 비교",
                        "observation_ids": ["obs_1", "obs_2"],
                        "dataset": "rows",
                        "plot": "table",
                    }],
                }],
            })
            cmp_payload = json.loads(empty_cmp.content[0].text)
            assert cmp_payload["status"] == "rejected"
            assert cmp_payload["retryable"] is True
            assert "comparison 패널은 동일한 표/시계열 구조" in cmp_payload["message"]

            retried = await session.call_tool("edit_canvas", {
                "operations": [{
                    "kind": "create",
                    "instruction": "비교표 추가",
                    "panels": [{
                        "type": "prose",
                        "title": "비교 정리",
                        "visualization": "공시 비교 요약",
                    }],
                }],
            })
            assert json.loads(retried.content[0].text)["status"] == "staged"
        return "재시도 후 캔버스에 반영했습니다."

    async def validate(program):
        return []

    async def stage(document, edits, ids):
        return {**document, "program": edits[0]["patches"][0]["program"], "blocks": [{"id": "new"}]}

    monkeypatch.setattr(agy_acp, "run_agy_acp", run)
    monkeypatch.setattr(turn_execution, "stage_draft_edits", stage)
    graph = build_research_canvas_agent(canvas_agent=research_brief, validator=validate)
    output = await graph.ainvoke({"question": "AAPL과 NVDA 10-K 비교표를 캔버스에 만들어줘"})
    assert output["result"]["answer"] == "재시도 후 캔버스에 반영했습니다."
    assert "공시 비교 요약" in output["result"]["patches"][0]["program"]


@pytest.mark.asyncio
async def test_agy_acp_exposes_complete_template_catalog_on_add_canvas_template(monkeypatch):
    from graph.agents.research_canvas_agent.nodes.canvas_templates import (
        CANVAS_TEMPLATE_QUESTIONS,
    )

    monkeypatch.setenv("RESEARCH_CANVAS_AGENT_RUNTIME", "agy-acp")

    async def run(request):
        tool = next(t for t in request.endpoint.tool_schemas if t.name == "add_canvas_template")
        for template_id in CANVAS_TEMPLATE_QUESTIONS.values():
            assert template_id in tool.description
        for expected in (
            "sample-financials",
            "sample-prices",
            "technical-analysis",
            "source-observations",
            "field-notes",
        ):
            assert expected in tool.description
        return "카탈로그 확인 완료"

    async def validate(program):
        return []

    monkeypatch.setattr(agy_acp, "run_agy_acp", run)
    graph = build_research_canvas_agent(canvas_agent=research_brief, validator=validate)
    output = await graph.ainvoke({"question": "실습 예제를 보여줘"})
    assert output["result"]["answer"] == "카탈로그 확인 완료"


def test_five_sector_fred_series_registered_in_catalog():
    from domains.research_canvas.data import FRED_CATALOG, FRED_UNITS

    expected = {
        "PSAVERT", "PMSAVE", "W006RC1Q027SBEA", "IMPGS",
        "GPDI", "GCE", "EXPGS", "NETEXP",
        "FEDFUNDS", "WALCL", "BUSLOANS", "TOTRESNS", "BAMLH0A0HYM2",
    }
    assert expected <= FRED_CATALOG.keys()
    assert expected <= FRED_UNITS.keys()


@pytest.mark.asyncio
async def test_agy_acp_read_fred_series_batch_registers_observations_and_edits(monkeypatch):
    from domains.research_canvas import data as canvas_data

    monkeypatch.setenv("RESEARCH_CANVAS_AGENT_RUNTIME", "agy-acp")
    sample_series = {
        "PSAVERT": [{"date": "2025-10-01", "value": 4.4}, {"date": "2026-10-01", "value": 4.6}],
        "BAMLH0A0HYM2": [{"date": "2026-12-15", "value": 3.1}, {"date": "2026-12-16", "value": 3.2}],
    }

    def fake_obs(series, start):
        return sample_series[series]

    monkeypatch.setattr(canvas_data, "read_fred_observations", fake_obs)

    async def run(request):
        async with (
            streamable_http_client(request.endpoint.url) as (read, write, _),
            ClientSession(read, write) as session,
        ):
            await session.initialize()
            batch_result = await session.call_tool("read_fred_series_batch", {
                "series_ids": ["PSAVERT", "BAMLH0A0HYM2", "PSAVERT"],
            })
            payload = json.loads(batch_result.content[0].text)
            assert payload["status"] == "ready"
            assert [item["series"] for item in payload["series"]] == ["PSAVERT", "BAMLH0A0HYM2"]
            obs_ids = [item["observationId"] for item in payload["series"]]
            assert obs_ids == ["observation_1", "observation_2"]
            assert payload["series"][0]["latest"] == {"date": "2026-10-01", "value": 4.6}
            assert payload["series"][0]["yearAgo"] == {"date": "2025-10-01", "value": 4.4}

            edit_result = await session.call_tool("edit_canvas", {
                "operations": [{
                    "kind": "create",
                    "instruction": "5섹터 주요 FRED 지표 추가",
                    "observationIds": obs_ids,
                    "panels": [
                        {
                            "type": "observation",
                            "title": "개인저축률 (PSAVERT)",
                            "observation_id": obs_ids[0],
                            "dataset": "rows",
                            "category": "date",
                            "value_fields": ["value"],
                            "plot": "line",
                        },
                        {
                            "type": "observation",
                            "title": "하이일드 스프레드 (BAMLH0A0HYM2)",
                            "observation_id": obs_ids[1],
                            "dataset": "rows",
                            "category": "date",
                            "value_fields": ["value"],
                            "plot": "line",
                        },
                    ],
                }],
            })
            assert json.loads(edit_result.content[0].text)["status"] == "staged"
        return "배치 조회 및 캔버스 반영 완료"

    async def validate(program):
        return []

    async def stage(document, edits, ids):
        return {**document, "program": edits[0]["patches"][0]["program"], "blocks": [{"id": "new"}]}

    monkeypatch.setattr(agy_acp, "run_agy_acp", run)
    monkeypatch.setattr(turn_execution, "stage_draft_edits", stage)
    graph = build_research_canvas_agent(canvas_agent=research_brief, validator=validate)
    output = await graph.ainvoke({"question": "PSAVERT와 BAMLH0A0HYM2를 보여줘"})
    assert output["result"]["answer"] == "배치 조회 및 캔버스 반영 완료"
    assert len(output["result"]["patches"]) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("stage_edit_first", [False, True])
async def test_agy_acp_recovers_observations_and_validated_edit_on_timeout(monkeypatch, stage_edit_first):
    from domains.research_canvas import data as canvas_data

    monkeypatch.setenv("RESEARCH_CANVAS_AGENT_RUNTIME", "agy-acp")
    monkeypatch.setattr(
        canvas_data, "read_fred_observations",
        lambda series, start: [{"date": "2026-10-01", "value": 4.6}],
    )

    async def run(request):
        async with (
            streamable_http_client(request.endpoint.url) as (read, write, _),
            ClientSession(read, write) as session,
        ):
            await session.initialize()
            batch_result = await session.call_tool("read_fred_series_batch", {
                "series_ids": ["PSAVERT"],
            })
            obs_id = json.loads(batch_result.content[0].text)["series"][0]["observationId"]
            if stage_edit_first:
                staged = await session.call_tool("edit_canvas", {
                    "operations": [{
                        "kind": "create",
                        "instruction": "개인저축률 추가",
                        "observationIds": [obs_id],
                        "panels": [{
                            "type": "observation",
                            "title": "개인저축률 (PSAVERT)",
                            "observation_id": obs_id,
                            "dataset": "rows",
                            "category": "date",
                            "value_fields": ["value"],
                            "plot": "line",
                        }],
                    }],
                })
                assert json.loads(staged.content[0].text)["status"] == "staged"
        raise TimeoutError("simulated timeout")

    async def validate(program):
        return []

    async def stage(document, edits, ids):
        return {**document, "program": edits[0]["patches"][0]["program"], "blocks": [{"id": "new"}]}

    monkeypatch.setattr(agy_acp, "run_agy_acp", run)
    monkeypatch.setattr(turn_execution, "stage_draft_edits", stage)
    graph = build_research_canvas_agent(canvas_agent=research_brief, validator=validate)
    output = await graph.ainvoke({"question": "PSAVERT 대시보드 만들어줘"})
    if stage_edit_first:
        assert "검증한 캔버스 변경을 반영했습니다" in output["result"]["answer"]
        assert len(output["result"]["patches"]) == 1
    else:
        assert "조사 실행 한도에 도달해" in output["result"]["answer"]
        assert "PSAVERT" in output["result"]["answer"]
        assert len(output["result"]["patches"]) == 1


@pytest.mark.asyncio
async def test_agy_acp_stages_flow_graph_visual_panel_and_catalog_includes_flow_graph(monkeypatch):
    from graph.subgraphs.openui_output import load_openui_catalog

    assert "FlowGraph(" in load_openui_catalog()
    monkeypatch.setenv("RESEARCH_CANVAS_AGENT_RUNTIME", "agy-acp")
    flow_program = (
        "root = Col([flow])\n"
        'flow = FlowGraph("5섹터 순환 모형", ['
        '{id:"s",label:"가계 저축 (S)",group:"누출",value:"PSAVERT 4.6%",tone:"warning"},'
        '{id:"banks",label:"시중은행",group:"금융",value:"BAMLH0A0HYM2 3.2%",tone:"success"},'
        '{id:"i",label:"기업 투자 (I)",group:"주입",value:"GPDI",tone:"info"}'
        '], ['
        '{source:"s",target:"banks",label:"예치"},'
        '{source:"banks",target:"i",label:"대출"},'
        '{source:"i",target:"s",label:"소득 순환",dashed:true}'
        '], "layered")'
    )

    async def run(request):
        async with (
            streamable_http_client(request.endpoint.url) as (read, write, _),
            ClientSession(read, write) as session,
        ):
            await session.initialize()
            edit_result = await session.call_tool("edit_canvas", {
                "operations": [{
                    "kind": "create",
                    "instruction": "5섹터 순환 FlowGraph 패널 생성",
                    "panels": [{
                        "type": "visual",
                        "title": "5섹터 거시경제 순환 모형",
                        "visualization": "노드-엣지 순환 흐름도",
                        "openui": flow_program,
                    }],
                }],
            })
            assert json.loads(edit_result.content[0].text)["status"] == "staged"
        return "FlowGraph 패널 반영 완료"

    async def validate(program):
        assert "FlowGraph(" in program
        return []

    async def stage(document, edits, ids):
        return {**document, "program": edits[0]["patches"][0]["program"], "blocks": [{"id": "new"}]}

    monkeypatch.setattr(agy_acp, "run_agy_acp", run)
    monkeypatch.setattr(turn_execution, "stage_draft_edits", stage)
    graph = build_research_canvas_agent(canvas_agent=research_brief, validator=validate)
    output = await graph.ainvoke({"question": "5섹터 순환 모형을 FlowGraph로 그려줘"})
    assert output["result"]["answer"] == "FlowGraph 패널 반영 완료"
    assert "FlowGraph(" in output["result"]["patches"][0]["program"]


@pytest.mark.asyncio
async def test_agy_acp_stages_derived_series_zscore_and_rejects_raw_zscore_misbinding(monkeypatch):
    from domains.research_canvas import data as canvas_data
    from domains.research_canvas import derived_series

    monkeypatch.setenv("RESEARCH_CANVAS_AGENT_RUNTIME", "agy-acp")
    eq_rows = [
        {"date": f"{y}-{m:02d}-01", "value": 40_000_000.0 + i * 2_000_000.0}
        for i, (y, m) in enumerate([(yr, mo) for yr in (2023, 2024, 2025) for mo in (1, 4, 7, 10)])
    ]
    gdp_rows = [
        {"date": f"{y}-{m:02d}-01", "value": 25_000.0 + i * 350.0}
        for i, (y, m) in enumerate([(yr, mo) for yr in (2023, 2024, 2025) for mo in (1, 4, 7, 10)])
    ]
    data_map = {"BOGZ1LM883164105Q": eq_rows, "GDP": gdp_rows}
    monkeypatch.setattr(canvas_data, "read_fred_observations", lambda code, _start: data_map[code])
    monkeypatch.setattr(derived_series, "read_fred_observations", lambda code, _start: data_map[code])

    async def run(request):
        async with (
            streamable_http_client(request.endpoint.url) as (read, write, _),
            ClientSession(read, write) as session,
        ):
            await session.initialize()
            raw_res = await session.call_tool("read_fred_series", {"series": "BOGZ1LM883164105Q"})
            raw_id = json.loads(raw_res.content[0].text)["observationId"]

            rejected = await session.call_tool("edit_canvas", {
                "operations": [{
                    "kind": "create",
                    "instruction": "잘못된 Z-score 차트",
                    "observationIds": [raw_id],
                    "panels": [{
                        "type": "observation",
                        "title": "버핏지수 z-score 차트",
                        "observation_id": raw_id,
                        "dataset": "rows",
                        "category": "date",
                        "value_fields": ["value"],
                        "plot": "line",
                    }],
                }],
            })
            rej_payload = json.loads(rejected.content[0].text)
            assert rej_payload["status"] == "rejected"
            assert rej_payload["retryable"] is True
            assert "analyze_derived_series" in rej_payload["message"]

            derived_res = await session.call_tool("analyze_derived_series", {
                "numerator_provider": "fred",
                "numerator_id": "BOGZ1LM883164105Q",
                "denominator_provider": "fred",
                "denominator_id": "GDP",
                "operation": "percent_ratio",
                "frequency": "quarterly",
                "lookback_years": 5,
                "standardization": "full_sample_zscore",
            })
            derived_payload = json.loads(derived_res.content[0].text)
            assert derived_payload["status"] == "ready"
            derived_id = derived_payload["observationId"]

            staged = await session.call_tool("edit_canvas", {
                "operations": [{
                    "kind": "create",
                    "instruction": "버핏지수 비율 및 Z-score 차트",
                    "observationIds": [derived_id],
                    "panels": [
                        {
                            "type": "observation",
                            "title": "버핏지수 (%)",
                            "observation_id": derived_id,
                            "dataset": "rows",
                            "category": "date",
                            "value_fields": ["value"],
                            "plot": "line",
                        },
                        {
                            "type": "observation",
                            "title": "버핏지수 Z-score (σ)",
                            "observation_id": derived_id,
                            "dataset": "rows",
                            "category": "date",
                            "value_fields": ["zScore"],
                            "plot": "line",
                        },
                    ],
                }],
            })
            assert json.loads(staged.content[0].text)["status"] == "staged"
        return "버핏지수 Z-score 차트 반영 완료"

    async def validate(program):
        return []

    async def stage(document, edits, ids):
        return {**document, "program": "\n".join(p["program"] for p in edits[0]["patches"]), "blocks": [{"id": "new"}]}

    monkeypatch.setattr(agy_acp, "run_agy_acp", run)
    monkeypatch.setattr(turn_execution, "stage_draft_edits", stage)
    graph = build_research_canvas_agent(canvas_agent=research_brief, validator=validate)
    output = await graph.ainvoke({"question": "버핏지수를 z score 기반의 차트로 표현해줘"})
    assert output["result"]["answer"] == "버핏지수 Z-score 차트 반영 완료"
    combined = "\n".join(p["program"] for p in output["result"]["patches"])
    assert 'Query("research_canvas_derived_series"' in combined
    assert "FinancialSeriesChart(" in combined
