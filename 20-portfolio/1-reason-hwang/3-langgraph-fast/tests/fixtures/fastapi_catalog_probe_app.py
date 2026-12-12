"""API fixture for the unified chat graph's OpenUI model-input boundary."""

from contextlib import asynccontextmanager
from unittest.mock import AsyncMock

from fastapi_parity_app import app, validation_lifespan
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel

from graph.agents.unified_chat_agent.workflow import (
    build_unified_chat_agent,
)
from graph.subgraphs.openui_output.prompts.catalog import load_openui_catalog
from graph.subgraphs.openui_output.workflow import validate_program
from tests.fixtures.openui_composition_model import CompositionModel
from tests.fixtures.openui_composition_http_app import priced_fixture

CAPTURED = []


class CatalogSpy(FakeMessagesListChatModel):
    def bind_tools(self, *args, **kwargs):
        return self

    def with_structured_output(self, schema):
        return self

    async def ainvoke(self, messages, config=None, **kwargs):
        CAPTURED.append(messages)
        return await CompositionModel().ainvoke(messages)


@asynccontextmanager
async def probe_lifespan(application):
    async with validation_lifespan(application):
        registry = application.state.graph_registry
        graph = build_unified_chat_agent(
            model=CatalogSpy(responses=[]),
            fetcher=priced_fixture,
            validator=validate_program,
            followups=AsyncMock(return_value={"followUps": [], "followUpsStatus": "unavailable"}),
        )
        registry.graphs["unified_chat_agent"] = graph.builder.compile(
            checkpointer=registry.checkpointer
        )
        from server.assistants.router import configure_graph_registry

        configure_graph_registry(registry.schemas())
        yield


@app.get("/qa/catalog-probe")
async def capture_status():
    catalog = load_openui_catalog()
    prompts = [messages[0].content for messages in CAPTURED]
    return {
        "calls": len(prompts),
        "latestCatalogExactPrefix": all(p.startswith(catalog) for p in prompts),
        "financialChartPlot": all("FinancialChartPlot(" in p for p in prompts),
        "legacyComponentsExcluded": all(
            name + "(" not in p
            for p in prompts
            for name in ("FinancialChart", "FinancialChartSummary", "FinancialChartMetadata", "Disclosure", "QueryPanel")
        ),
        "catalogQuery": all("technical_analysis_catalog" in p for p in prompts),
        "serverContextConstraints": all("Follow the server-supplied presentationContext constraints" in p for p in prompts),
        "modelOwnsCompleteProgram": all("complete OpenUI program" in p for p in prompts),
        "allowedScope": all("presentationContext" in p for p in prompts),
    }


app.router.lifespan_context = probe_lifespan
