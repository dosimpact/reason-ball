import json

import pytest
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.tools import tool

from graph.primary_graphs.research_canvas_agent.node.deep_research import research_brief
from graph.primary_graphs.research_canvas_agent.tools import prompt_catalog


def browse(action, path="", offset=0):
    return prompt_catalog.canvas_prompt_catalog.invoke({"action": action, "path": path, "offset": offset})


@pytest.fixture
def catalog(tmp_path, monkeypatch):
    root = tmp_path / "catalog"
    root.mkdir()
    monkeypatch.setattr(prompt_catalog, "_CATALOG", root)
    return root


def test_catalog_pages_names_without_loading_rule_contents(catalog):
    topic = catalog / "rules"
    topic.mkdir()
    for number in range(42):
        (topic / f"{number:02}.md").write_bytes(b"\xff")
    (topic / "notes.txt").touch()
    (topic / ".hidden.md").touch()
    assert browse("list")["entries"] == [{"type": "directory", "path": "rules"}]
    first = browse("list", "rules")
    second = browse("list", "rules", first["nextOffset"])
    last = browse("list", "rules", second["nextOffset"])
    entries = first["entries"] + second["entries"] + last["entries"]
    assert [entry["path"] for entry in entries] == [f"rules/{i:02}.md" for i in range(42)]
    assert all(set(entry) == {"path", "type"} for entry in entries)
    assert last["nextOffset"] is None
    (topic / "latest-8-K.md").write_bytes(b"\xff")
    filtered = prompt_catalog.canvas_prompt_catalog.invoke({"action": "list", "path": "rules", "name_contains": "8-k"})
    assert filtered["entries"] == [{"path": "rules/latest-8-K.md", "type": "rule"}]
    assert browse("read", "rules/00.md")["status"] == "unavailable"


def test_read_pages_respect_unicode_and_authoring_limit(catalog):
    rule = catalog / "규칙.md"
    text = "영업이익과 매출을 확인한다.\n" * 500
    rule.write_text(text, encoding="utf-8")
    first = browse("read", rule.name)
    second = browse("read", rule.name, first["nextOffset"])
    assert first["content"] + second["content"] == text
    assert second["nextOffset"] is None
    rule.write_bytes(b"a" * (prompt_catalog._RULE_BYTES + 1))
    assert browse("read", rule.name)["status"] == "unavailable"


def test_only_visible_regular_markdown_inside_catalog_is_readable(catalog, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "private.md").write_text("outside")
    (catalog / "link").symlink_to(outside)
    (catalog / "shortcut.md").symlink_to(outside / "private.md")
    (catalog / ".hidden.md").write_text("hidden")
    (catalog / "notes.txt").write_text("hidden")
    assert browse("list")["entries"] == []
    for path in ["link/private.md", "shortcut.md", "../outside/private.md",
                 str(outside / "private.md"), "folder\\file.md", ".hidden.md", "notes.txt"]:
        assert browse("read", path)["status"] == "unavailable"
    assert browse("list", "link")["status"] == "unavailable"


@pytest.mark.asyncio
async def test_graph_reads_methodology_without_creating_observations():
    class Model(FakeMessagesListChatModel):
        def bind_tools(self, tools, **kwargs):
            assert "canvas_prompt_catalog" in {item.name for item in tools}
            return self

        def _generate(self, messages, stop=None, run_manager=None, **kwargs):
            previous = messages[-1]
            if isinstance(previous, ToolMessage):
                assert previous.name == "canvas_prompt_catalog"
                assert "Item 2.02" in json.loads(previous.text)["content"]
            return super()._generate(messages, stop, run_manager, **kwargs)

    rule = "filings/latest-current-report.md"
    model = Model(responses=[
        AIMessage(content="", tool_calls=[{
            "name": "canvas_prompt_catalog", "args": {"action": "read", "path": rule}, "id": "rule",
        }]),
        AIMessage(content="확인한 방법을 적용합니다."),
    ])
    result = await research_brief(model, "공시 분석 방법", "", None, lambda _: None, canvas={})
    assert result.completed
    assert result.observations == {}


@pytest.mark.asyncio
async def test_catalog_traversal_preserves_research_budget_and_stops_at_its_own_limit(monkeypatch):
    from graph.primary_graphs.research_canvas_agent.node import deep_research

    class Model(FakeMessagesListChatModel):
        def bind_tools(self, tools, **kwargs):
            return self

    monkeypatch.setattr(deep_research, "_MAX_READS", 1)
    monkeypatch.setattr(deep_research, "_MAX_MODEL_TURNS", 2)
    catalog = prompt_catalog.canvas_prompt_catalog
    guard = deep_research._ResearchTools(
        {catalog.name, "list_fred_series"}, set(), set(), lambda _: None, None, lambda: False,
    )

    @tool
    def list_fred_series() -> dict:
        """List available FRED series."""
        return {"status": "ready"}

    def call(name, args, index):
        return AIMessage(content="", tool_calls=[{"id": str(index), "name": name, "args": args}])

    responses = [
        call(catalog.name, {"action": "list"}, index)
        for index in range(prompt_catalog.MAX_CATALOG_CALLS)
    ]
    responses.extend([call("list_fred_series", {}, "fred"), AIMessage(content="Done")])
    result = await deep_research._invoke_loop(*deep_research._research_inputs(
        Model(responses=responses), [catalog, list_fred_series], guard, "Research", {}, (),
    ))
    assert result.text == "Done"
    assert guard.reads == 1 and guard.catalog_reads == prompt_catalog.MAX_CATALOG_CALLS
    assert catalog not in guard.available_tools([catalog], [], [])
