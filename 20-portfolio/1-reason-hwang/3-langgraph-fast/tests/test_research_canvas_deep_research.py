import json

import pytest
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, ToolMessage
from pydantic import Field

from graph.agents.research_canvas_agent.nodes.deep_research import (
    research_brief,
)
from graph.agents.research_canvas_agent.tools.research import (
    filing_collection,
)
from graph.agents.research_canvas_agent.tools.research.qualitative_sources import (
    read_qualitative_references,
)


class ResearchModel(FakeMessagesListChatModel):
    observations_seen: list[dict] = Field(default_factory=list)

    def bind_tools(self, tools, **kwargs):
        names = {candidate.name for candidate in tools}
        required = {
            "list_fred_series", "read_fred_series", "fundsmith_filing", "calculate_volume_profile",
            "read_qualitative_references", "calculate_monthly_index_changes", "write_todos",
        }
        assert required <= names
        assert not {"task", "ls", "read_file", "execute"} & names
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.observations_seen = [
            json.loads(message.content)
            for message in messages
            if isinstance(message, ToolMessage) and message.name == "fundsmith_filing"
        ]
        return super()._generate(messages, stop, run_manager, **kwargs)


def _call(name, args, call_id):
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": call_id}])


class FilingRecoveryModel(ResearchModel):
    tool_results: dict[str, dict] = Field(default_factory=dict)
    collection_visible: list[bool] = Field(default_factory=list)

    def bind_tools(self, tools, **kwargs):
        self.collection_visible.append("collect_missing_sec_filings" in {candidate.name for candidate in tools})
        return super().bind_tools(tools, **kwargs)

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.tool_results = {
            message.tool_call_id: json.loads(message.content)
            for message in messages
            if isinstance(message, ToolMessage)
            and message.name in {"read_company_filings", "collect_missing_sec_filings"}
        }
        return super()._generate(messages, stop, run_manager, **kwargs)


_FILING_SNAPSHOT = {
    "source": "SEC EDGAR",
    "rows": [{"metric": "Revenue", "unit": "USD", "periodEnd": "2026-09-30", "value": 100}],
}


@pytest.mark.asyncio
@pytest.mark.parametrize("public_fallback", [False, True])
async def test_filing_recovery_collects_once_and_requires_verified_reread(monkeypatch, public_fallback):
    calls = []
    events = []
    collected = False
    read_cache = {}
    public_snapshot = {
        "source": "SEC EDGAR Company Facts",
        "localMissing": True,
        "rows": [{**_FILING_SNAPSHOT["rows"][0], "value": 50}],
    }

    async def read(query):
        if query.ticker not in read_cache:
            calls.append(("read", query.ticker))
            read_cache[query.ticker] = _FILING_SNAPSHOT if collected else (
                public_snapshot if public_fallback else {}
            )
        return read_cache[query.ticker]

    async def collect(ticker, *args, **kwargs):
        nonlocal collected
        calls.append(("collect", ticker))
        collected = True
        return {"status": "collected"}

    async def stage(operations, observations):
        pytest.fail("Editing must wait for the SEC read to be repeated")

    monkeypatch.setattr(filing_collection, "collect_missing_sec_filings", collect)
    recover = "collect_missing_sec_filings"
    model = FilingRecoveryModel(responses=[
        _call(recover, {"ticker": "NVDA"}, "premature"),
        _call("read_company_filings", {"ticker": "NVDA"}, "missing"),
        _call(recover, {"ticker": "AAPL"}, "different-company"),
        _call(recover, {"ticker": "nvda"}, "collect"),
        _call(recover, {"ticker": "NVDA"}, "duplicate"),
        _call("edit_canvas", {"operations": [{"kind": "delete", "blockIds": ["old"]}]}, "edit-before-reread"),
        _call("read_company_filings", {"ticker": "NVDA"}, "verified"),
        AIMessage(content="The filing reported 100 USD in revenue."),
    ])
    question = "Read NVDA's recent SEC filings and report revenue." if public_fallback else "How much does NVDA make?"
    result = await research_brief(
        model, question, "NVDA", read, lambda _: None,
        canvas={}, stage_canvas_edit=stage, writer=events.append, invalidate_sec=read_cache.pop,
    )

    assert model.collection_visible[0] == public_fallback
    assert model.collection_visible[2]
    assert calls == [("read", "NVDA"), ("collect", "NVDA"), ("read", "NVDA")]
    assert model.tool_results["collect"]["status"] == "collected"
    for blocked in ("premature", "different-company", "duplicate"):
        assert model.tool_results[blocked]["status"] == "not_collected"
    assert result.brief == "The filing reported 100 USD in revenue."
    evidence, = result.observations.values()
    assert evidence["tool"] == "read_company_filings"
    assert evidence["payload"]["rows"][0]["value"] == 100
    assert {event["activity"]["status"] for event in events
            if event.get("activity", {}).get("id") == "collect"} == {"running", "success"}


@pytest.mark.asyncio
@pytest.mark.parametrize("already_available", [True, False])
async def test_filing_recovery_preserves_existing_data_and_never_treats_failure_as_evidence(
    monkeypatch, already_available,
):
    calls = []

    async def read(query):
        return _FILING_SNAPSHOT if already_available else {}

    async def collect(ticker, *args, **kwargs):
        calls.append(ticker)
        return {"status": "not_collected", "reason": "issuer_not_found"}

    monkeypatch.setattr(filing_collection, "collect_missing_sec_filings", collect)
    model = FilingRecoveryModel(responses=[
        _call("read_company_filings", {"ticker": "NVDA"}, "read"),
        _call("collect_missing_sec_filings", {"ticker": "NVDA"}, "collect"),
        _call("collect_missing_sec_filings", {"ticker": "NVDA"}, "retry"),
        AIMessage(content="The filing reported 100 USD in revenue."),
    ])
    result = await research_brief(
        model, "Read NVDA's recent SEC filings and report revenue.", "NVDA", read, lambda _: None,
        canvas={},
    )

    assert calls == ([] if already_available else ["NVDA"])
    assert model.tool_results["collect"]["status"] == "not_collected"
    if already_available:
        assert result.observations["observation_1"]["tool"] == "read_company_filings"
    else:
        assert not result.observations
        assert "100 USD" not in result.brief
        assert "NVDA" in result.brief and "티커" in result.brief


@pytest.mark.asyncio
async def test_connected_agent_uses_typed_edit_and_streams_latest_real_todos():
    calls = []
    events = []

    async def read(query):
        pytest.fail(f"Unexpected connector request: {query}")

    async def stage(operations, observations):
        calls.append((operations, observations))
        return {"status": "staged", "blockIds": ["a"]}

    class EditingModel(ResearchModel):
        bound_tool_names: list[set[str]] = Field(default_factory=list)

        def bind_tools(self, tools, **kwargs):
            names = {candidate.name for candidate in tools}
            self.bound_tool_names.append(names)
            if "edit_canvas" in names:
                edit = next(candidate for candidate in tools if candidate.name == "edit_canvas")
                assert edit.args_schema.model_json_schema()["properties"]["operations"]["items"]["discriminator"]["propertyName"] == "kind"
                return super().bind_tools(tools, **kwargs)
            return self

    pending = [{"content": "Move the selected block", "status": "in_progress"}]
    done = [{"content": "Move the selected block", "status": "completed"}]
    move = {"kind": "move", "blockId": "a", "direction": "down"}
    model = EditingModel(responses=[
        _call("write_todos", {"todos": pending}, "plan"),
        _call("edit_canvas", {"operations": [move]}, "move"),
        _call("write_todos", {"todos": done}, "finish"),
        _call("edit_canvas", {"operations": [move]}, "repeated-move"),
        _call("write_todos", {"todos": pending}, "reopened-plan"),
        AIMessage(content="I moved the selected block down."),
    ])

    result = await research_brief(
        model, "Move this block down.", None, read, lambda _: None,
        canvas={"selectedBlockIds": ["a"]}, stage_canvas_edit=stage, writer=events.append,
    )

    assert calls == [([move], {})]
    assert result.completed
    assert result.brief == "I moved the selected block down."
    assert [names for names in model.bound_tool_names if "edit_canvas" not in names] == [{"write_todos"}]
    assert [event["todos"] for event in events if event["type"] == "todos"] == [pending, done]
    assert [event["activity"] for event in events if event["type"] == "status"] == [
        {"id": "move", "name": "edit_canvas", "status": "running"},
        {"id": "move", "name": "edit_canvas", "status": "success"},
    ]


@pytest.mark.asyncio
async def test_connected_agent_leaves_successful_stage_uncommittable_after_timeout():
    calls = []

    async def read(query):
        pytest.fail(f"Unexpected connector request: {query}")

    async def stage(operations, observations):
        calls.extend(operations)
        return {"status": "staged"}

    class TimingOutModel(ResearchModel):
        def _generate(self, messages, stop=None, run_manager=None, **kwargs):
            if any(isinstance(message, ToolMessage) for message in messages):
                raise TimeoutError
            return super()._generate(messages, stop, run_manager, **kwargs)

    delete = {"kind": "delete", "blockIds": ["a"]}
    model = TimingOutModel(responses=[_call("edit_canvas", {"operations": [delete]}, "delete")])

    result = await research_brief(
        model, "Delete the selected block.", None, read, lambda _: None,
        canvas={"selectedBlockIds": ["a"]}, stage_canvas_edit=stage,
    )

    assert calls == [delete]
    assert not result.completed
    assert "실행 한도" in result.brief


@pytest.mark.asyncio
async def test_research_loop_reads_evidence_and_reuses_specialist_observation_id():
    queries = []
    statuses = []

    async def read(query):
        queries.append(query)
        return {
            "source": "FRED",
            "unit": "Percent",
            "rows": [{"date": "2025-01-02", "value": 4.2}],
        }

    model = ResearchModel(responses=[
        _call("write_todos", {"todos": [{"content": "Compare two reported series", "status": "in_progress"}]}, "plan"),
        _call("list_fred_series", {}, "discover"),
        _call("read_fred_series", {"series": "DGS10"}, "read"),
        _call("fundsmith_filing", {}, "first_filing"),
        _call("fundsmith_filing", {}, "same_filing"),
        AIMessage(content="DGS10 was 4.2 percent on 2025-01-02."),
    ])
    result = await research_brief(
        model, "Ten-year yield and the Fundsmith holdings", None, read, statuses.append
    )

    assert [query.series for query in queries] == ["DGS10"]
    assert result.brief == "DGS10 was 4.2 percent on 2025-01-02."
    assert len(statuses) == 5
    assert any("Fundsmith 13F" in event for event in statuses)
    assert list(result.observations) == ["observation_1"]
    observation = result.observations["observation_1"]
    assert observation["tool"] == "fundsmith_filing"
    assert observation["args"] == {}
    assert observation["source"].startswith("https://www.sec.gov/")
    assert observation["payload"]["rows"]
    assert [message["observationId"] for message in model.observations_seen] == [
        "observation_1", "observation_1"
    ]


@pytest.mark.asyncio
async def test_research_loop_rejects_unavailable_evidence_and_unregistered_tool():
    async def read(query):
        return {"unit": "Percent", "rows": [{"date": "unknown", "value": 4.2}]}

    model = ResearchModel(responses=[
        _call("task", {}, "unregistered"),
        _call("read_fred_series", {"series": "DGS10"}, "invalid_rows"),
        AIMessage(content="This claim has no evidence."),
    ])
    result = await research_brief(model, "Ten-year yield", None, read, lambda _: None)

    assert result.brief == "조회한 자료에서 날짜와 단위를 확인할 수 있는 관측값을 확보하지 못했습니다."
    assert not result.observations


@pytest.mark.asyncio
async def test_research_preserves_monthly_price_changes_without_yoy_baseline(monkeypatch):
    from graph.agents.research_canvas_agent.tools.research import (
        monthly_comparison,
    )

    monkeypatch.setattr(monthly_comparison, "read_fred_observations", lambda *_: [
        {"date": "2026-01-01", "value": 100.0},
        {"date": "2026-02-01", "value": 101.0},
    ])
    model = ResearchModel(responses=[
        _call("calculate_monthly_index_changes", {"series_ids": ["CPIAUCSL"], "months": 2}, "changes"),
        AIMessage(content="CPIAUCSL rose 1 percent month over month in February 2026."),
    ])

    async def read(query):
        pytest.fail(f"Unexpected connector read: {query}")

    result = await research_brief(model, "Show monthly US CPI", None, read, lambda _: None)
    observed, = result.observations.values()
    assert observed["tool"] == "calculate_monthly_index_changes"
    assert not observed["payload"]["rows"]
    assert observed["payload"]["changes"] == [{"date": "2026-02", "CPIAUCSL": 1.0}]
    assert observed["payload"]["sources"][0]["url"].endswith("/series/CPIAUCSL")


@pytest.mark.asyncio
async def test_research_brief_retains_curated_sources_without_market_observations():
    async def read(query):
        pytest.fail(f"A qualitative pipeline question should not require a market query: {query}")

    model = ResearchModel(responses=[
        _call("read_qualitative_references", {"topic": "oil_routes"}, "routes"),
        AIMessage(content="PHMSA describes how transmission pipelines link crude to refineries."),
    ])
    result = await research_brief(
        model, "Explain where pipelines deliver crude oil", None, read, lambda _: None
    )

    assert "PHMSA" in result.brief
    payload = result.observations["observation_1"]["payload"]
    assert payload["evidenceKind"] == "curated_reference"
    assert payload["scopeNote"]
    assert "asOf" not in payload
    sources = {source["id"]: source["url"] for source in payload["sources"]}
    assert all(sources[row["reference"]].startswith("https://") for row in payload["rows"])
    assert all(row["origin"] and row["destination"] for row in payload["rows"])
    rows = {row["subject"]: row for row in payload["rows"]}
    assert rows["원유"]["destination"] == "정유소"
    assert rows["천연가스액(NGL)"]["destination"] == "분별 시설"
    assert sources[rows["천연가스액(NGL)"]["reference"]] == (
        "https://www.eia.gov/todayinEnergy/detail.php?id=51458"
    )


@pytest.mark.parametrize(
    ("topic", "subject", "fact_fragment", "scope_fragment", "source_url"),
    [
        (
            "tanker_classes", "Aframax", "80,000~120,000 DWT", "분류",
            "https://www.eia.gov/todayinenergy/detail.php?id=17991",
        ),
        (
            "oil_price_transmission", "자동차 연료 CPI", "연료 소매 가격", "가격 전가율",
            "https://www.bls.gov/cpi/factsheets/motor-fuel.htm",
        ),
        (
            "quality_investing", "기업의 품질", "투하자본수익률", "2023년 주주 서한",
            "https://www.fundsmith.co.uk/media/31plodnq/2023-fef-annual-letter-to-shareholders.pdf",
        ),
        (
            "tiger_lineage", "Philippe Laffont", "통신 분야", "공식 약력",
            "https://www.coatue.com/ctek/why-ctek",
        ),
    ],
)
def test_qualitative_topics_keep_localized_scope_and_official_source_paths(
    topic, subject, fact_fragment, scope_fragment, source_url
):
    payload = read_qualitative_references.invoke({"topic": topic})
    row = next(row for row in payload["rows"] if row["subject"] == subject)
    urls = {source["id"]: source["url"] for source in payload["sources"]}

    assert payload["evidenceKind"] == "curated_reference"
    assert scope_fragment in payload["scopeNote"]
    assert fact_fragment in row["fact"]
    assert urls[row["reference"]] == source_url


@pytest.mark.asyncio
async def test_research_loop_retains_specialist_evidence_after_timeout():
    class TimingOutModel(ResearchModel):
        def _generate(self, messages, stop=None, run_manager=None, **kwargs):
            if any(isinstance(message, ToolMessage) for message in messages):
                raise TimeoutError
            return super()._generate(messages, stop, run_manager, **kwargs)

    async def read(query):
        pytest.fail(f"Unexpected connector request: {query}")

    model = TimingOutModel(responses=[_call("fundsmith_filing", {}, "filing")])
    result = await research_brief(model, "Fundsmith holdings", None, read, lambda _: None)

    assert "실행 한도" in result.brief
    assert result.observations["observation_1"]["tool"] == "fundsmith_filing"


@pytest.mark.asyncio
async def test_research_loop_verifies_proposed_fred_series_before_lookup(monkeypatch):
    attempts = []
    queries = []

    def resolve_series(series):
        attempts.append(series)
        if series == "HOUST":
            return {
                "title": "New Privately-Owned Housing Units Started",
                "unit": "Thousands of Units",
                "frequency": "Monthly",
                "sourceUrl": "https://fred.stlouisfed.org/series/HOUST",
            }
        return {}

    monkeypatch.setattr("domains.research_canvas.fred_series.resolve_series", resolve_series)

    async def read(query):
        queries.append(query.series)
        return {"source": "FRED", "rows": [{"date": "2025-01-01", "value": 1366}]}

    model = ResearchModel(responses=[
        _call("read_fred_series", {"series": "INVALIDSERIES"}, "invalid"),
        _call("read_fred_series", {"series": "HOUST"}, "housing"),
        AIMessage(content="HOUST reported 1,366 thousand units in January 2025."),
    ])
    result = await research_brief(model, "How many homes were started?", None, read, lambda _: None)

    assert attempts == ["INVALIDSERIES", "HOUST"]
    assert queries == ["HOUST"]
    assert result.brief == "HOUST reported 1,366 thousand units in January 2025."
    assert not result.observations


@pytest.mark.asyncio
async def test_saved_canvas_staged_edit_has_separate_bounded_summary(monkeypatch):
    import asyncio
    import time

    from graph.agents.research_canvas_agent.nodes import deep_research

    class SlowSummary(FakeMessagesListChatModel):
        def bind_tools(self, tools, **kwargs):
            return self

        async def _agenerate(self, messages, stop=None, run_manager=None, **kwargs):
            if any(isinstance(message, ToolMessage) for message in messages):
                await asyncio.sleep(30)
            return await super()._agenerate(messages, stop, run_manager, **kwargs)

    async def stage(operations, observations):
        return {"status": "staged", "operations": operations}

    async def read(query):
        pytest.fail("Follow-up edit does not need a connector")

    monkeypatch.setattr(deep_research, "_POST_EDIT_SUMMARY_SECONDS", 0.04)
    model = SlowSummary(responses=[_call(
        "edit_canvas", {"operations": [{"kind": "move", "blockId": "a", "direction": "down"}]}, "move",
    )])
    start = time.monotonic()
    result = await deep_research.research_brief(
        model, "선택한 카드를 아래로 이동해 주세요.", None, read, lambda _: None,
        canvas={"newCanvas": False}, stage_canvas_edit=stage,
    )
    assert time.monotonic() - start < 4
    assert result.completed and result.summary_pending
    assert "최종 요약을 마치지" in result.brief


@pytest.mark.asyncio
async def test_saved_canvas_timeout_before_edit_does_not_recover():
    class FailBeforeEdit(FakeMessagesListChatModel):
        def bind_tools(self, tools, **kwargs):
            return self

        def _generate(self, messages, stop=None, run_manager=None, **kwargs):
            raise TimeoutError

    async def not_used(*_args):
        pytest.fail("Timed out before a validated edit")

    result = await research_brief(
        FailBeforeEdit(responses=[]), "선택한 카드를 수정해 주세요.", None, not_used, lambda _: None,
        canvas={"newCanvas": False}, stage_canvas_edit=not_used,
    )
    assert not result.completed and not result.summary_pending
