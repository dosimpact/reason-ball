import json

import pytest
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, ToolMessage

from graph.primary_graphs.research_canvas_agent.deep_research import research_brief


class ResearchModel(FakeMessagesListChatModel):
    observations_seen: list[dict] = []

    def bind_tools(self, tools, **kwargs):
        names = {candidate.name for candidate in tools}
        required = {
            "list_fred_series", "read_fred_series", "fundsmith_filing", "calculate_volume_profile"
        }
        assert required <= names
        assert not {"task", "ls", "read_file", "execute", "write_todos"} & names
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
    assert len(statuses) == 4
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
