"""Run a bounded model and tool loop for canvas research and edits."""

from __future__ import annotations

import asyncio
import json
import os
import re
import time
from collections.abc import Awaitable, Callable
from datetime import date
from typing import TYPE_CHECKING, Annotated, Literal

from langchain.agents.middleware import TodoListMiddleware
from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
)
from langchain_core.tools import tool
from langgraph.constants import CONFIG_KEY_CHECKPOINTER
from langgraph.errors import GraphRecursionError
from langgraph.prebuilt import ToolNode
from langgraph.runtime import Runtime
from pydantic import Field

from domains.research_canvas.data import (
    FRED_CATALOG,
    ResearchCanvasDataError,
    SecLocalDataMissing,
)
from domains.research_canvas.sec_revenue import revenue_window
from domains.sec_modeling.pilot_filing_context import synthesis_rows

from ..prompts.compose import (
    PromptSelection,
    compose_prompt,
    focused_sec_graph,
    select_prompt_profiles,
)
from ..prompts.research import _CANVAS_PROMPT, _PROMPT, _TODO_PROMPT
from ..prompts.turn import SEC_PILOT_PROMPT
from ..tools.editing.canvas_edit_input import CanvasEdits
from ..tools.prompt_catalog import MAX_CATALOG_CALLS, canvas_prompt_catalog
from ..tools.research.market_rsi import rsi_evidence
from .canvas_templates import CANVAS_TEMPLATE_QUESTIONS, CanvasTemplateId

_TEMPLATE_CATALOG = "; ".join(
    f"{template_id}={question}"
    for question, template_id in CANVAS_TEMPLATE_QUESTIONS.items()
)
from .diagnostics import log_failure
from .openui.edit_validation import edit_deadline
from .openui.panels.sec_fiscal_views import _quarter_slots
from .provider_tool_search import ResearchToolSearch
from .research_guard import (
    PreparedResearch as PreparedResearch,
    ResearchResult as ResearchResult,
    _EDIT_TOOLS as _EDIT_TOOLS,
    _SPECIALIST_ACTIVITY as _SPECIALIST_ACTIVITY,
    _TOOL_ACTIVITY as _TOOL_ACTIVITY,
    _ResearchTools as _ResearchTools,
    _annual_financial_evidence as _annual_financial_evidence,
    _build_observation as _build_observation,
    _iso_day as _iso_day,
    _label as _label,
    _number as _number,
    _rows as _rows,
    _sec_rows as _sec_rows,
    _time_series as _time_series,
    _url as _url,
)
from .research_loop import (
    ResearchLoopContext,
    ResearchLoopState,
    ResearchModelTurnLimit,
    research_loop,
)

if TYPE_CHECKING:
    from ..schemas import ResearchCanvasQuery

_MAX_READS = 16
_MAX_EDIT_ATTEMPTS = 3
_MAX_MODEL_TURNS = 12
_RESEARCH_TIMEOUT_SECONDS = 90
_POST_EDIT_SUMMARY_SECONDS = 8
_BROAD_FILING_CANVAS_TIMEOUT_SECONDS = 150
_BROAD_DASHBOARD_TIMEOUT_SECONDS = 210
_MAX_TOOL_RESULT = 24_000

_Symbol = Annotated[str, Field(pattern=r"^[A-Za-z0-9.^=_-]{1,40}$")]
_Series = Annotated[str, Field(pattern=r"^[A-Za-z0-9_]{1,80}$")]


def _research_inputs(model, tools, guard, prompt, context, skill_messages):
    planning = TodoListMiddleware(system_prompt=_TODO_PROMPT)
    tools = [*tools, *planning.tools]
    dependencies = ResearchLoopContext(
        model=ResearchToolSearch(model), tools=tools, guard=guard, planning=planning,
        tool_node=ToolNode(tools, awrap_tool_call=guard.awrap_tool_call),
        skill_messages=skill_messages, max_model_turns=_MAX_MODEL_TURNS,
    )
    state: ResearchLoopState = {"messages": [
        SystemMessage(content=f"{prompt}\n\n{planning.system_prompt}"),
        HumanMessage(content=json.dumps(context, ensure_ascii=False)),
    ]}
    return dependencies, state


async def _invoke_loop(dependencies, state):
    output = await research_loop.ainvoke(
        state,
        config={"recursion_limit": 3 * (dependencies.max_model_turns + MAX_CATALOG_CALLS) + 3,
                "configurable": {CONFIG_KEY_CHECKPOINTER: None}},
        context=dependencies,
    )
    return output["answer"]


async def _run_pilot_research(model, tool, guard, context, skill_messages=()):
    """Retrieve once over the full question and leave the only model turn for synthesis."""
    question = context["question"]
    dates = re.findall(r"(?<!\d)\d{4}-\d{2}-\d{2}(?!\d)", question)
    as_of = context["today"]
    for filing_date in reversed(dates):
        try:
            as_of = date.fromisoformat(filing_date).isoformat()
        except ValueError:
            continue
        break
    forms = list(dict.fromkeys(re.findall(r"(?<![A-Z0-9-])(?:10-K|10-Q|20-F)(?![A-Z0-9-])", question.upper())))
    call = AIMessage(content="", tool_calls=[{
        "name": tool.name, "id": "sec-pilot-search",
        "args": {"query": question[:1000], "asOf": as_of, "forms": forms},
    }])
    result = await ToolNode([tool], awrap_tool_call=guard.awrap_tool_call).ainvoke(
        {"messages": [call], "todos": [], "todo_errors": {}},
        runtime=Runtime(),
    )
    payload = guard._read_tool_result(result["messages"][0])
    rows = payload.get("rows", [])
    if not rows:
        message = (
            "설정된 SEC 어휘 그래프 파일럿의 색인 또는 조회 연결을 확인하지 못했습니다."
            if payload.get("status") == "source_unavailable"
            else "선택한 SEC 어휘 그래프 파일럿 범위에서 질문을 뒷받침할 공시 문장을 찾지 못했습니다."
        )
        return AIMessage(content=message)
    evidence = guard.pilot_filing_synthesis or synthesis_rows(rows)
    prompt = SEC_PILOT_PROMPT
    try:
        async with asyncio.timeout(35):
            summary = await model.ainvoke([
                SystemMessage(content=prompt),
                HumanMessage(content=json.dumps({"question": question, "evidence": evidence}, ensure_ascii=False)),
                *skill_messages,
            ])
        if isinstance(summary, AIMessage) and not summary.tool_calls and summary.text.strip():
            return summary
        log_failure("sec_pilot_summary_unavailable", reason="empty_model_summary")
    except (TimeoutError, ValueError) as error:
        log_failure("sec_pilot_summary_unavailable", error_type=type(error).__name__)
    return AIMessage(content=(
        "SEC 공시에서 관련 발췌문을 찾았습니다. 자동 해석을 완료하지 못했습니다. "
        "아래 공시 근거에서 원문과 명시된 관계의 방향을 확인할 수 있습니다."
    ))


def prepare_research(
    model,
    question: str,
    ticker: str | None,
    read: Callable[[ResearchCanvasQuery], Awaitable[dict]],
    status: Callable[[str], None],
    *,
    canvas: dict | None = None,
    stage_canvas_edit: Callable[[list[dict], dict[str, dict]], Awaitable[dict]] | None = None,
    stage_canvas_template: Callable[[CanvasTemplateId], Awaitable[dict]] | None = None,
    writer: Callable[[dict], None] | None = None,
    prompt_selection: PromptSelection | None = None,
    skill_messages: tuple[HumanMessage, ...] | list[HumanMessage] = (),
    invalidate_sec: Callable[[str], None] | None = None,
    sec_pilot: bool | None = None,
    basic_ticker: str | None = None,
    agent_edits: bool = False,
) -> PreparedResearch | ResearchResult:
    """Return the final answer and verified observations, with edits staged by the caller."""
    from ..schemas import (
        ClosingPriceQuery,
        FredQuery,
        PriceQuery,
        SecQuarterQuery,
        SecQuery,
    )
    from ..tools.research.conditional_returns import compare_conditional_monthly_returns
    from ..tools.research.filing_collection import (
        MAX_COLLECTIONS,
        sec_collection_ticker,
    )
    from ..tools.research.filing_collection import (
        collect_missing_sec_filings as collect_local_filings,
    )
    from ..tools.research.filing_evidence import read_filing_evidence
    from ..tools.research.liquidity_comparison import compare_liquidity_stocks
    from ..tools.research.monthly_comparison import (
        calculate_monthly_index_changes,
        compare_monthly_series,
    )
    from ..tools.research.monthly_phase import analyze_monthly_threshold
    from ..tools.research.qualitative_sources import read_qualitative_references
    from ..tools.research.research_metrics import (
        RESEARCH_METRIC_TOOLS,
        volume_profile_tool,
    )
    from ..tools.research.research_sources import source_tools
    from ..tools.research.sec_research import (
        build_canvas_sec_pilot_tool,
        build_canvas_sec_tools,
        is_sec_pilot_turn,
    )

    @tool
    def list_fred_series() -> dict:
        """List supported FRED series IDs, subjects, geographic coverage, frequency and units."""
        return FRED_CATALOG

    async def observe(query: ResearchCanvasQuery, metadata: dict | None = None) -> dict:
        return _build_observation(query, await read(query), metadata)

    async def _fetch_fred_series(series: str) -> dict:
        series = series.upper()
        definition = FRED_CATALOG.get(series)
        metadata = {}
        if not definition:
            from domains.research_canvas.fred_series import resolve_series

            metadata = await asyncio.to_thread(resolve_series, series)
            if not metadata and not re.search(
                rf"(?<![\w]){re.escape(series)}(?![\w])", question, re.IGNORECASE
            ):
                return {"series": series, "status": "no_data", "reason": "FRED did not verify this series ID."}
        evidence = await observe(FredQuery(series=series), metadata)
        return {"series": series, "definition": definition or metadata.get("title"), **evidence}

    @tool
    async def read_fred_series(series: _Series) -> dict:
        """Read dated FRED observations for a catalog, user-supplied or verifiable series ID.

        For an ID outside the initial catalog, check the returned official title, unit
        and frequency against the question before using the observations.
        """
        return await _fetch_fred_series(series)

    @tool
    async def read_fred_series_batch(
        series_ids: Annotated[list[_Series], Field(min_length=1, max_length=16)],
    ) -> dict:
        """Read multiple FRED series in parallel in one call (up to 16 series IDs).

        Use this whenever 3 or more FRED series are needed; returns an observationId and
        latest/prior values for each ready series.
        """
        unique_ids = list(dict.fromkeys(series.upper() for series in series_ids))
        semaphore = asyncio.Semaphore(6)

        async def _bounded(series_id: str) -> tuple[str, dict]:
            async with semaphore:
                return series_id, await _fetch_fred_series(series_id)

        results = await asyncio.gather(*(_bounded(sid) for sid in unique_ids))
        ready_items = []
        unavailable = {}
        for series_id, item in results:
            if item.get("status") == "ready" and item.get("rows"):
                ready_items.append(item)
            else:
                unavailable[series_id] = item.get("reason") or item.get("message") or item.get("status") or "no_data"
        return {
            "status": "ready" if ready_items else "no_data",
            "items": ready_items,
            "unavailable": unavailable,
        }


    selection = prompt_selection or select_prompt_profiles(question)
    filing_research = "filings" in (selection.primary, *selection.supporting)
    graph_only = focused_sec_graph(question, selection)
    active_sec_ticker = sec_collection_ticker(ticker) if ticker else None
    sec_locks: dict[str, asyncio.Lock] = {}
    incomplete_filings: dict[str, tuple] = {}
    collection_attempts: set[str] = set()
    collection_outcomes: dict[str, dict] = {}

    @tool
    async def read_company_filings(
        ticker: _Symbol,
        revenue_quarters: Annotated[int | None, Field(ge=1, le=24)] = None,
        annual_years: Annotated[int | None, Field(ge=1, le=3)] = None,
    ) -> dict:
        """Read reported corporate financials. Set revenue_quarters for standalone quarterly USD revenue and YoY (default 8 when count omitted by user),
        or annual_years for fiscal-year revenue, operating income and operating margin. Use one scope at a time.
        """
        ticker = sec_collection_ticker(ticker)
        if revenue_quarters is not None and annual_years is not None:
            return {"status": "invalid_request", "reason": "Choose annual_years or revenue_quarters."}
        async with sec_locks.setdefault(ticker, asyncio.Lock()):
            query = (
                SecQuarterQuery(ticker=ticker, metric="revenue", quarters=revenue_quarters)
                if revenue_quarters else SecQuery(ticker=ticker)
            )
            try:
                snapshot = await read(query)
            except ResearchCanvasDataError as error:
                snapshot = {"error": str(error), "localMissing": isinstance(error, SecLocalDataMissing)}
            evidence = _build_observation(query, snapshot)
            if annual_years is not None and not snapshot.get("error"):
                evidence = _annual_financial_evidence(snapshot, annual_years)
            read_args = ("read_company_filings", ticker)
            guard.mark_sec_rechecked(ticker, read_args)
            local_missing = (
                not snapshot
                or evidence.get("status") == "no_data"
                or snapshot.get("localMissing") is True
            )
            if local_missing:
                incomplete_filings[ticker] = read_args
            if revenue_quarters is not None and evidence.get("status") == "ready":
                recent, missing = revenue_window(snapshot, revenue_quarters)
                note = f"최근 {revenue_quarters}개 분기 중 연결 매출 {len(recent)}개 확인."
                if snapshot.get("freshnessNote"):
                    note += " " + snapshot["freshnessNote"]
                if any(row.get("nineMonthUrl") for row in recent):
                    note += " 산출 Q4는 같은 회계연도의 연간 매출에서 9개월 누적 매출을 차감했습니다."
                evidence = {
                    "status": "ready" if recent else "no_data",
                    "source": snapshot.get("source"),
                    "sourceUrl": recent[-1]["filingUrl"] if recent else None,
                    "frequency": "quarterly", "evidenceKind": "quarterly_revenue",
                    "asOf": recent[-1]["periodEnd"] if recent else None,
                    "rows": recent,
                    "unit": "USD",
                    "fieldUnits": {"value": "USD", "revenueUsdBillions": "billion USD", "yoyPct": "%"},
                    "requestedCount": revenue_quarters, "observationCount": len(recent),
                    "missingCount": len(missing), "missingPeriods": missing, "scopeNote": note,
                    "freshnessNote": snapshot.get("freshnessNote"),
                    "submissionsUrl": _url(snapshot.get("submissionsUrl")),
                    "sources": [
                        {"id": row["periodEnd"] + suffix, "url": row[field]}
                        for row in recent for field, suffix in (("filingUrl", ""), ("nineMonthUrl", " 9M"))
                        if row.get(field)
                    ],
                }
            if local_missing:
                evidence["localMissing"] = True
            return {"ticker": ticker, **evidence}

    @tool
    async def read_filing_report(
        ticker: _Symbol,
        form: Literal["10-Q", "10-K", "8-K", "10-Q/A", "10-K/A", "8-K/A"] = "10-Q",
        report_date: str = "",
        year: Annotated[int | None, Field(ge=1994, le=2100)] = None,
        quarter: Annotated[int | None, Field(ge=1, le=4)] = None,
    ) -> dict:
        """Verify the original SEC filing and read consolidated comparisons and material passages.

        Use the requested form and fiscal year/quarter, or report_date for the exact period end.
        Omit period filters only for the latest filing of that form.
        """
        ticker = sec_collection_ticker(ticker)
        async with sec_locks.setdefault(ticker, asyncio.Lock()):
            evidence = await read_filing_evidence(ticker, form, report_date, year, quarter)
            read_args = ("read_filing_report", ticker, form, report_date, year, quarter)
            guard.mark_sec_rechecked(ticker, read_args)
            if (
                evidence.get("storedDocument") is False
                or (
                    evidence.get("status") in {"partial", "unavailable"}
                    and "storedDocument" not in evidence
                    and evidence.get("reason") not in {"source_unavailable", "invalid_request"}
                )
            ):
                incomplete_filings[ticker] = read_args
            return evidence

    def mentions_issuer(identity: str) -> bool:
        token = re.escape(identity.strip()).replace(r"\-", r"[.-]")
        return bool(token and re.search(
            rf"(?<![A-Za-z0-9.]){token}(?![A-Za-z0-9.-])", question, re.IGNORECASE
        ))

    def issuer_in_scope(ticker: str) -> bool:
        return filing_research or ticker == active_sec_ticker or mentions_issuer(ticker)

    def listed(args: dict, ticker: str | None, missing: bool) -> None:
        replay = ("list_sec_filings", args)
        for pending in list(guard.sec_rechecks):
            guard.mark_sec_rechecked(pending, replay)
        if not ticker:
            return
        ticker = sec_collection_ticker(ticker)
        if not missing:
            if incomplete_filings.get(ticker) == replay:
                del incomplete_filings[ticker]
            return
        explicit_issuer = ticker == active_sec_ticker or any(
            mentions_issuer(value) for value in (ticker, args.get("companyName"), args.get("cik")) if value
        )
        if explicit_issuer:
            incomplete_filings[ticker] = replay

    @tool
    async def collect_missing_sec_filings(
        ticker: _Symbol,
        report_date: Annotated[str, Field(max_length=10)] = "",
        year: Annotated[int | None, Field(ge=1994, le=2100)] = None,
    ) -> dict:
        """Collect recent SEC documents for a requested issuer after a read finds missing local evidence.

        Use either the original requested report_date (YYYY-MM-DD) or fiscal year when known.
        Collection completion is separate from evidence. After collection, re-run the filing read
        using its original filters before making claims or editing the canvas.
        """
        ticker = sec_collection_ticker(ticker)
        if not issuer_in_scope(ticker):
            return {"ticker": ticker, "status": "not_collected", "reason": "ticker_out_of_scope"}
        if ticker not in incomplete_filings:
            return {"ticker": ticker, "status": "not_collected", "reason": "prerequisite_missing"}
        async with sec_locks.setdefault(ticker, asyncio.Lock()):
            if ticker in collection_attempts or len(collection_attempts) >= MAX_COLLECTIONS:
                return {"ticker": ticker, "status": "not_collected", "reason": "research_limit"}
            missing_read = incomplete_filings[ticker]
            if missing_read[0] == "read_filing_report":
                _, _, _, original_date, original_year, _ = missing_read
                if (report_date and original_date and report_date != original_date) or (
                    year is not None and original_year is not None and year != original_year
                ):
                    return {"ticker": ticker, "status": "not_collected", "reason": "period_mismatch"}
                report_date, year = report_date or original_date, year if year is not None else original_year
            if missing_read[0] == "list_sec_filings" and (since := missing_read[1].get("since")):
                if (report_date and report_date != since) or (year is not None and year != int(since[:4])):
                    return {"ticker": ticker, "status": "not_collected", "reason": "period_mismatch"}
                report_date = since
            collection_attempts.add(ticker)
            guard.sec_rechecks[ticker] = missing_read
            result = await collect_local_filings(ticker, report_date=report_date, year=year)
            collection_outcomes[ticker] = result
            if result.get("status") == "collected":
                if invalidate_sec is not None:
                    invalidate_sec(ticker)
                guard.refresh_sec_observations(ticker)
            else:
                guard.sec_rechecks.pop(ticker, None)
            return result

    @tool
    async def read_sec_quarters(
        ticker: _Symbol,
        metric: Literal["netIncome", "dilutedEps"],
        quarters: Annotated[int, Field(ge=1, le=12)] = 4,
        through: date | None = None,
    ) -> dict:
        """Read standalone fiscal quarters with SEC filing links. Set through to the last permissible filing date."""
        ticker = sec_collection_ticker(ticker)
        query = SecQuarterQuery(ticker=ticker, metric=metric, quarters=quarters, through=through)
        unit = "USD" if metric == "netIncome" else "USD/shares"
        async with sec_locks.setdefault(ticker, asyncio.Lock()):
            snapshot = await read(query)
        if not snapshot or snapshot.get("error") or snapshot.get("status") == "unavailable":
            return _build_observation(query, snapshot)
        slots = _quarter_slots(snapshot, quarters, metric, unit, through)
        rows = [row for _, row in slots if row is not None and _url(row.get("filingUrl"))]
        evidence = _build_observation(query, {
            "source": snapshot.get("source"),
            "sourceUrl": rows[0]["filingUrl"] if rows else None,
            "rows": rows,
            "frequency": "quarterly",
        })
        missing = [period for period, row in slots if row is None or not _url(row.get("filingUrl"))]
        return {
            **evidence,
            "ticker": ticker,
            "metric": metric,
            "unit": unit,
            "through": through.isoformat() if through else None,
            "submissionsUrl": _url(snapshot.get("submissionsUrl")),
            "quarterlyFilings": snapshot.get("quarterlyFilings", [])[:quarters],
            "dateBasis": (
                "rows.filed belongs to that row's form and accession. An 8-K Exhibit 99.1 earnings release "
                "and a quarterlyFilings 10-K or 10-Q covering the same period are distinct submissions. "
                "Cite each date with its form. Different accessions can have different dates without conflict."
            ),
            "requestedCount": quarters,
            "observationCount": len(rows),
            "missingCount": len(missing),
            "missingPeriods": missing,
            "sources": [{"id": row["periodEnd"], "url": row["filingUrl"]} for row in rows],
        }

    @tool
    async def read_market_closes(
        ticker: _Symbol,
        interval: Literal["1d", "1wk"] = "1d",
        count: Annotated[int, Field(ge=2, le=200)] = 63,
        auto_adjust: Annotated[bool, Field(description=(
            "Use true for price and technical-indicator charts. False is a separate unadjusted "
            "dataset for explicit raw-close observations or valuation calculations."
        ))] = True,
        rsi_period: Annotated[int, Field(ge=2, le=50)] = 14,
    ) -> dict:
        """Read completed closes, highest volume and Wilder RSI on adjusted prices with prior history."""
        ticker = ticker.upper()
        query_type = PriceQuery if auto_adjust else ClosingPriceQuery
        query = query_type(ticker=ticker, interval=interval, count=count)
        snapshot = await read(query)
        evidence = _build_observation(query, snapshot)
        if auto_adjust and snapshot and snapshot.get("bars") and not snapshot.get("error"):
            evidence["rsi"] = rsi_evidence(snapshot, rsi_period)
        return {"ticker": ticker, "interval": interval, "requestedCount": count, **evidence}

    from ..tools.research.cash_flow import cash_tool, plan_context, run_plan
    from ..tools.research.valuation import calculate_valuation

    saved = (canvas or {}).pop("_savedModels", [])
    focus, previous, revision = plan_context(question, canvas, saved)
    cash=cash_tool(read)
    specialist_tools = [
        *([cash] if focus else []),
        calculate_valuation,
        compare_conditional_monthly_returns,
        compare_liquidity_stocks,
        compare_monthly_series,
        calculate_monthly_index_changes,
        analyze_monthly_threshold,
        *RESEARCH_METRIC_TOOLS,
        *source_tools,
        volume_profile_tool(read),
        read_qualitative_references,
    ]
    research_tools = [
        read_fred_series,
        read_fred_series_batch,
        read_market_closes,
        *specialist_tools,
    ]
    sec_tools, sec_evidence_names = build_canvas_sec_tools(on_listing=listed) if filing_research else ([], set())
    if graph_only:
        research_tools = [item for item in research_tools if item.name != "fundsmith_filing"]
    else:
        research_tools.extend([read_company_filings, read_sec_quarters])
        if filing_research:
            research_tools.append(read_filing_report)
    evidence_names = {item.name for item in research_tools} | sec_evidence_names
    connected = canvas is not None
    recorded_names = evidence_names if connected else {
        read_sec_quarters.name, *(item.name for item in specialist_tools)
    } | sec_evidence_names
    tools = [canvas_prompt_catalog, list_fred_series, *research_tools, *sec_tools, collect_missing_sec_filings]
    edit_lock = asyncio.Lock()
    if connected and stage_canvas_edit is not None:
        stage = stage_canvas_edit

        from ..tools.editing.agent_edit_input import AgentEditInput

        @tool(args_schema=AgentEditInput if agent_edits else None)
        async def edit_canvas(operations: CanvasEdits) -> dict:
            """Stage an ordered batch of changes to the current canvas using known block IDs."""
            async with edit_lock:
                if guard.sec_rechecks:
                    return {"status": "rejected", "code": "filing_reread_required", "retryable": True}
                return await stage(
                    [operation.model_dump(mode="json", exclude_none=True) for operation in operations],
                    guard.observations.copy(),
                )

        tools.append(edit_canvas)
    if connected and stage_canvas_template is not None:
        stage_template = stage_canvas_template

        @tool(
            description=(
                "Stage a fixed Research Canvas starter or workbook template on an empty canvas "
                f"by exact template_id. Templates: {_TEMPLATE_CATALOG}"
            )
        )
        async def add_canvas_template(template_id: CanvasTemplateId) -> dict:
            async with edit_lock:
                if guard.sec_rechecks:
                    return {"status": "rejected", "code": "filing_reread_required", "retryable": True}
                return await stage_template(template_id)

        tools.append(add_canvas_template)
    pilot = is_sec_pilot_turn(question) if sec_pilot is None else sec_pilot
    generation = os.getenv("SEC_LEXICAL_PILOT_GENERATION", "")
    mode = os.getenv("SEC_LEXICAL_PILOT_MODE", "B")
    pilot_available = bool(generation) and mode in {"A", "B", "C"}
    if pilot and not pilot_available:
        return ResearchResult("저장된 SEC 어휘 그래프 파일럿의 공시 색인이 설정되지 않았습니다.", {})
    if pilot_available and (pilot or filing_research):
        pilot_tool = build_canvas_sec_pilot_tool(generation, mode)
        if pilot:
            tools = [item for item in tools if item.name == "edit_canvas"]
            evidence_names = set()
            recorded_names = set()
        tools.append(pilot_tool)
        evidence_names.add(pilot_tool.name)
        recorded_names.add(pilot_tool.name)

    guard = _ResearchTools(
        {"write_todos", *(item.name for item in tools)}, evidence_names, recorded_names, status, writer,
        lambda: not pilot and (filing_research or any(issuer_in_scope(issuer) for issuer in incomplete_filings)),
    )
    guard.followup_edit = connected and canvas.get("newCanvas") is False
    status("조사 질문에 필요한 데이터와 계산을 확인하고 있습니다.")
    context = {"question": question, "ticker": ticker, "today": date.today().isoformat()}
    if connected:
        context["canvas"] = canvas
    # Multi-filing or multi-series dashboard turns can require many fetches and
    # validated rendering under the same deadline in both local and CLI runtimes.
    if connected and not pilot:
        if len(set(re.findall(r"\b[A-Z][A-Z0-9]{2,}\b", question))) >= 4 or len(question) >= 800:
            timeout_seconds = _BROAD_DASHBOARD_TIMEOUT_SECONDS
        elif selection.primary == "filings" and selection.scope == "broad":
            timeout_seconds = _BROAD_FILING_CANVAS_TIMEOUT_SECONDS
        else:
            timeout_seconds = _RESEARCH_TIMEOUT_SECONDS
    else:
        timeout_seconds = _RESEARCH_TIMEOUT_SECONDS
    deadline = time.monotonic() + timeout_seconds
    guard.synthesis_at = deadline - min(18, timeout_seconds / 4)
    base = f"{_PROMPT}\n\n{_CANVAS_PROMPT}" if connected else _PROMPT
    prompt = compose_prompt(base, phase="research", selection=selection)
    if pilot_available and filing_research and not pilot:
        prompt += (
            "\nFor cross-issuer discovery when the user does not know the ticker, "
            "use search_sec_lexical_pilot. Cite its evidenceUrl with the supported filing excerpt."
        )
    if graph_only and not pilot:
        prompt += (
            "\nFor this graph request, use list_sec_filings and the available SEC graph/original-text tools. "
            "Only an empty first-page filing list with localMissing=true can justify a collection. "
            "After collection repeat that list with the same issuer, form and filters. Empty graph evidence "
            "or unpublished modeling alone never justifies collecting a filing."
        )

    def recover_edit() -> ResearchResult:
        message = "검증된 편집을 반영합니다. 최종 요약을 마치지 못해 확인된 변경과 계산만 표시합니다."
        status(message)
        guard.recovered_edit = ResearchResult(message, guard.observations, summary_pending=True)
        return guard.recovered_edit

    def fail(error: Exception) -> ResearchResult:
        if isinstance(error, ResearchModelTurnLimit):
            reason = "model_turn_limit"
        elif isinstance(error, GraphRecursionError):
            reason = "graph_recursion_limit"
        else:
            reason = "wall_clock_timeout" if time.monotonic() >= deadline else "upstream_timeout"
        log_failure(
            "research_limit_reached", reason=reason, error_type=type(error).__name__,
            timeout_seconds=timeout_seconds, reads=guard.reads, catalog_reads=guard.catalog_reads,
            edit_attempts=guard.edit_attempts,
        )
        if guard.followup_edit and guard.validated_edit and not guard.sec_rechecks:
            return recover_edit()
        if not guard.sec_rechecks and not guard.edit_attempts:
            rescued=[]
            for obs in guard.observations.values():
                payload=obs["payload"]
                rows=payload.get("rows") or []
                if not rows or not isinstance(rows[-1],dict):
                    continue
                last=rows[-1]
                day=last.get("date") or last.get("periodEnd") or last.get("time")
                unit=last.get("unit") or payload.get("unit") or payload.get("currency")
                value=last.get("value",last.get("close"))
                source=last.get("filingUrl") or payload.get("sourceUrl")
                if _iso_day(day) and _number(value) and _label(unit):
                    label=payload.get("series") or payload.get("ticker") or _TOOL_ACTIVITY.get(obs["tool"],"관측값")
                    rescued.append([str(label),day,str(value),unit,[source] if _url(source) else []])
            if rescued:
                guard.observations["cash"]={"tool":"partial_evidence","payload":{
                    "headers":["항목","기준일","관측값","단위","출처"],"rows":rescued[:12],
                    "notes":["실행 한도 도달 · 확인된 마지막 관측값만 표시합니다. 추가 분석은 미완료입니다."],
                    "sources":[],"title":"부분 결과 · 확인한 근거"}}
        if writer and guard.observations:
            writer({"type":"todos","todos":[{"content":"남은 근거와 분석 확인 (실행 한도 도달)","status":"pending"}]})
        message = "조사 실행 한도에 도달해 일부 조회와 해석을 마치지 못했습니다."
        status(message)
        notes = list(dict.fromkeys(note for item in guard.observations.values()
                                   if (note := item["payload"].get("scopeNote"))))
        for item in guard.observations.values():
            data = item["payload"]
            series = data.get("series")
            if series and data.get("rows") and _label(data.get("unit")):
                last = data["rows"][-1]
                if _iso_day(last.get("date")) and _number(last.get("value")):
                    notes.append(f"{series} · {last['date']} {last['value']:g} {data['unit']}")
            elif data.get("summary"):
                notes.append(str(data["summary"]))
        return ResearchResult(
            "\n\n".join([message, *notes[:8]])[:2400], guard.observations, completed=False
        )

    def finish(final: BaseMessage) -> ResearchResult:
        if guard.recovered_edit is not None:
            return guard.recovered_edit
        completed = isinstance(final, AIMessage) and not final.tool_calls and bool(final.text.strip())
        if not completed and guard.followup_edit and guard.validated_edit and not guard.sec_rechecks:
            return recover_edit()
        if collection_outcomes and not guard.has_evidence and completed:
            reasons = {
                "issuer_not_found": "SEC에 등록된 발행사 티커를 확인하지 못했습니다.",
                "invalid_ticker": "SEC 공시를 수집할 수 있는 티커 형식이 아닙니다.",
                "period_out_of_scope": "요청 기간이 수집 가능한 최근 2년 범위를 벗어납니다.",
                "collection_timeout": "제한 시간 안에 SEC 공시 수집 완료를 확인하지 못했습니다.",
                "collection_unavailable": "SEC 공시 수집 완료를 확인하지 못했습니다.",
            }
            brief = "\n".join(
                f"{issuer} — {reasons.get(result.get('reason'), '수집 후 다시 조회했으나 원문 또는 보고 수치를 확인하지 못했습니다.')}"
                for issuer, result in collection_outcomes.items()
            )
            return ResearchResult(brief, guard.observations)
        if (connected or guard.has_evidence) and completed:
            brief = final.text.strip() if "cash" in guard.observations else final.text.strip()[:2400]
            if not connected:
                status("확인한 관측값과 출처를 바탕으로 조사 결과를 정리했습니다.")
            return ResearchResult(brief, guard.observations)
        if connected:
            return ResearchResult("", guard.observations, completed=False)
        if guard.has_evidence:
            return ResearchResult("", guard.observations, completed=completed)
        if guard.valuation_error:
            return ResearchResult(guard.valuation_error, {}, completed=completed)
        if guard.attempted_evidence:
            return ResearchResult(
                "조회한 자료에서 날짜와 단위를 확인할 수 있는 관측값을 확보하지 못했습니다.", {},
                completed=completed,
            )
        return ResearchResult("", {}, completed=completed)

    dependencies, state = _research_inputs(model, tools, guard, prompt, context, skill_messages)
    if (basic_ticker and connected and stage_canvas_edit is not None and filing_research
            and not (pilot or graph_only or agent_edits)):
        from .basic_overview import run_overview

        return PreparedResearch(
            dependencies, state, deadline, finish, fail,
            lambda: run_overview(basic_ticker, model, read_filing_report, read_company_filings, edit_canvas, guard),
        )
    if focus and not pilot:
        return PreparedResearch(
            dependencies, state, deadline, finish, fail,
            lambda: run_plan(question, ticker, model, cash, guard, skill_messages, read, previous, revision),
        )
    return PreparedResearch(
        dependencies, state, deadline, finish, fail,
        (lambda: _run_pilot_research(model, pilot_tool, guard, context, skill_messages)) if pilot else None,
    )


async def research_brief(model, question, ticker, read, status, **kwargs) -> ResearchResult:
    prepared = prepare_research(model, question, ticker, read, status, **kwargs)
    if isinstance(prepared, ResearchResult):
        return prepared
    token = edit_deadline.set(prepared.deadline)
    try:
        async with asyncio.timeout(max(0, prepared.deadline - time.monotonic())):
            final = (await prepared.pilot() if prepared.pilot is not None
                     else await _invoke_loop(prepared.dependencies, prepared.state))
    except (TimeoutError, GraphRecursionError) as error:
        return prepared.fail(error)
    finally:
        edit_deadline.reset(token)
    return prepared.finish(final)
