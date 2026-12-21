"""Run a Research Canvas turn and prepare its changes for the commit node."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime
from typing import Literal
from uuid import uuid4

from langchain_core.exceptions import OutputParserException
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import TypeAdapter, ValidationError

from domains.research_canvas.data import (
    FRED_CATALOG,
    ResearchCanvasDataError,
    SecLocalDataMissing,
    read_fred,
    read_sec,
)
from domains.research_canvas.oecd_cli import cli_comparison
from domains.research_canvas.sec_alternative import indexed_filings as filing_alternative
from domains.research_canvas.sec_quarters import read_sec_quarters
from domains.technical_analysis.chart_v2 import build_v2
from domains.technical_analysis.report import AgentIndicator, warmup_count
from graph.shared.tools.yahoo_finance import (
    PriceProviderError,
    fetch_historical_prices,
    load_prices,
)
from graph.subgraphs.openui_output import (
    GeneratedUI,
    load_openui_catalog,
    validate_program,
)
from infrastructure.llm.ui_model import ModelSettings
from infrastructure.technical_analysis.talib import TaLibAnalysisEngine

from ..prompts.compose import select_prompt_profiles
from ..prompts.turn import (
    ANSWER_PROMPT,
    EDIT_PROMPT,
    SYNTHESIS_PROMPT,
)
from ..schemas import (
    BLOCK_LIMIT_MESSAGE,
    MAX_CANVAS_PROGRAM_LENGTH,
    CanvasBlock,
    CanvasBlockLimitError,
    ClosingPriceQuery,
    FredQuery,
    PanelPlan,
    Plan,
    PriceQuery,
    Request,
    ResearchCanvasQuery,
    SecQuarterQuery,
    SecQuery,
)
from ..state import ResearchCanvasState
from ..tools.editing.agent_edit_input import AgentPanel
from ..tools.research.filing_collection import sec_collection_ticker
from ..tools.research.market_indicators import indicator_notes
from ..tools.research.market_rsi import describe_rsi, rsi_evidence, rsi_observations
from ..tools.research.verified_observations import (
    FRED_CHART_SERIES,
    read_verified_observations,
    single_fred_series,
    verified_fred_summary,
    verified_observation_request,
    verified_observation_summary,
    verified_observation_views,
)
from . import deep_research
from .agent_runtime import run_agent_research
from .basic_overview import basic_issuer
from .canvas_templates import (
    CANVAS_TEMPLATE_QUESTIONS,
    STARTER_TEMPLATES,
    CanvasTemplateId,
)
from .conversation import project_conversation
from .deep_research import research_brief
from .diagnostics import log_failure
from .draft_document import stage_draft_edits
from .edit_batch import stage_edit_batch
from .openui.answer_evidence import (
    bounded_program,
    displayed_evidence,
    related_state,
    source_links,
)
from .openui.edit_validation import (
    CanvasProgramValidationError,
    ensure_edit_budget,
    repair_additions,
    validation_failure,
)
from .openui.panels.basic_overview import introduction_patch
from .openui.panels.commodity_programs import commodity_completion, commodity_prices
from .openui.panels.filing_report import (
    filing_report_blocks,
    select_filing_evidence,
    write_filing_brief,
)
from .openui.panels.observation_panel import observation_catalog
from .openui.panels.sec_fiscal_views import (
    observed_ttm_inputs,
    overview_quarter,
    quarterly_net_income_panel,
    quarterly_revenue_panels,
    requested_fiscal_view,
    requested_quarterly_net_income,
    requested_quarterly_revenue,
    requested_ttm_per,
    ttm_per_panel,
)
from .openui.panels.valuation_scenario import combine_scenarios
from .openui.program import (
    NAME,
    append_children,
    company_overview,
    new_canvas_item_errors,
    reachable_statements,
    render,
    scoped_patch,
    statements,
)
from .openui.program import literal as _literal
from .openui.rendering import _explicit_rsi, _visual_program
from .openui.rich_text import (
    RichTextEdit,
    editable_bindings,
    editor_bindings,
    rich_text_block,
    rich_text_excerpt,
)
from .plan_views import reconcile_views
from .planning import (
    _company_introduction_ticker,
    _market_chart_plan,
    _plan_turn,
    _simple_commodity_request,
)
from .research_response import (
    fresh_observations_requested,
    research_lead,
    source_refresh_summary,
)
from .turn_draft_helpers import (
    _append_sec_pilot_evidence_links,
    _cash_patch,
    _context_summary,
    _draft_bindings,
    _draft_request,
    _existing_queries,
    _existing_valuations,
    _price_bindings,
    _query_fields,
    _query_line,
    _query_value,
    _resolved_query,
    _sec_pilot_table_patch,
    _state_binding,
    _template_panels,
    _ticker_binding,
    _turn_result,
    _validated_edit_summary,
    _valuation_patch,
    _valuation_summary,
    _visible_query,
)
from .turn_evidence import (
    _bounded_evidence,
    _indicator_evidence,
    _panel_completion,
    _read_verified_fred,
    _sec_graph_render_context,
    _source_metadata,
    _synthesis_evidence,
    _synthesis_observation,
    _verified_ttm_symbols,
)
from .turn_panel_renderer import (
    RetryableAgentEditError,
    generate_panels as _render_panels,
)

logger = logging.getLogger(__name__)







def _requires_unavailable_wilshire(question: str, prior_questions: list[str]) -> bool:
    exact_source = r"valley\s*ai|wilshire\s*5000"
    metric = r"버핏|buffett|gdp|시가총액|market\s*cap"
    alternative = r"\bBOGZ1LM8831641[01]5Q\b|\bNCBEILQ027S\b|(?:Fed\s*Z\.1|프록시|대체\s*지표)\s*(?:기준|로|으로|를 사용)|(?:use|with)\s+(?:the\s+)?(?:proxy|Fed\s*Z\.1)"
    if re.search(alternative, question, re.I):
        return False
    if re.search(exact_source, question, re.I) and re.search(metric, question, re.I):
        return True
    follow_up = r"^\s*(?:(?:그걸(?:로)?|이걸|위 지표를|그 지표를|버핏\s*지수를?)\s+)?(?:z[-_ ]?score\b|표준화)"
    if not re.search(follow_up, question, re.I):
        return False
    for prior in reversed(prior_questions):
        if re.search(alternative, prior, re.I):
            return False
        if re.search(exact_source, prior, re.I) and re.search(metric, prior, re.I):
            return True
        if not re.search(follow_up, prior, re.I):
            break
    return False


def _read_price(query: PriceQuery) -> dict:
    settings = [
        AgentIndicator.model_validate(item) for item in json.loads(query.instances)
    ]
    if len(settings) > 40:
        raise ValueError("가격 조회 지표 개수 제한을 초과했습니다.")
    prices, metadata = load_prices(
        query.ticker,
        query.interval,
        query.count,
        warmup_count(settings),
        fetch_historical_prices,
        auto_adjust=not isinstance(query, ClosingPriceQuery),
    )
    result = TaLibAnalysisEngine().analyze(
        prices, query.interval, [item.request() for item in settings]
    )
    return build_v2(prices, metadata, settings, query.count, result)


async def _data_reader(query: ResearchCanvasQuery) -> dict:
    if isinstance(query, PriceQuery):
        return await asyncio.to_thread(_read_price, query)
    if isinstance(query, SecQuarterQuery):
        return await read_sec_quarters(query.ticker, query.metric, query.quarters, query.through)
    if isinstance(query, SecQuery):
        if query.overview:
            return await read_sec(query.ticker, overview=True)
        return await read_sec(query.ticker)
    return await asyncio.to_thread(read_fred, query.series)


def build_turn_execution(
    *,
    model=None,
    validator=None,
    researcher=None,
    canvas_agent=None,
    reader: Callable[[ResearchCanvasQuery], Awaitable[dict]] = _data_reader,
):
    async def check(program: str) -> list[str]:
        if validator:
            return await validator(program)
        return await validate_program(program, research_canvas=True)

    async def execute(
        request: Request, writer, *, prepared_edit=None, observed=None,
        connected_model=None, cached_reader=None, original_question=None, edit_target_ids=None,
        reference_context=None, skill_messages=(), rendered_prices=None, agent_edit=None, scenario_bindings=None,
    ):
        def status(message: str) -> None:
            writer({"type": "status", "message": message})

        async def read_tool(name: str, operation: Callable[[], Awaitable[dict]]) -> dict:
            call_id = uuid4().hex

            def emit(phase: Literal["running", "success", "error"], message: str):
                writer(
                    {
                        "type": "status",
                        "message": f"{name} {message}",
                        "activity": {"id": call_id, "name": name, "status": phase},
                    }
                )

            emit("running", "중")
            try:
                result = await operation()
            except Exception:
                emit("error", "실패")
                raise
            if not result or "error" in result:
                emit("error", "실패")
            else:
                emit("success", "완료")
            return result

        status("리서치 캔버스의 조회 조건과 패널을 준비하고 있습니다.")
        current = statements(request.program) if request.program else {}
        existing_queries = _existing_queries(current, request.state or {}) if prepared_edit == "create" else {}
        canvas = {block.id: block for block in request.canvas or []}
        context = {**{block.id: block for block in request.blocks or []}, **canvas}
        normalized = request.model_dump(
            exclude={"canvas", "blocks", "program", "supportsExtendedCharts", "workbook", "richTextState", "skillIds"},
            exclude_none=True,
        )
        normalized["canvas"] = [_context_summary(block) for block in context.values()]
        normalized["hasProgram"] = bool(current)
        skill_context = {"selectedSkills": [message.text for message in skill_messages]} if skill_messages else {}
        normalized.update(skill_context)
        if original_question:
            normalized["turnContext"] = original_question
        if reference_context:
            normalized["references"] = reference_context
        read_cache: dict[tuple[type, str], dict] = {}
        consulted: list[ResearchCanvasQuery] = []
        patches = []

        def invalidate_sec(ticker: str) -> None:
            for query in consulted:
                if isinstance(query, SecQuery) and sec_collection_ticker(query.ticker) == ticker:
                    read_cache.pop((type(query), query.model_dump_json()), None)

        active_researcher = researcher or research_brief
        research_options = (
            {"invalidate_sec": invalidate_sec, "skill_messages": skill_messages} if active_researcher is deep_research.research_brief else {}
        )

        async def read(query: ResearchCanvasQuery, *, verified_fred: bool = False) -> dict:
            key = (type(query), query.model_dump_json())
            if key not in read_cache:
                consulted.append(query)
                if isinstance(query, PriceQuery):
                    name = f"Yahoo Finance 가격 조회 ({query.ticker})"
                elif isinstance(query, SecQuery):
                    name = f"SEC 공시 조회 ({query.ticker})"
                else:
                    name = f"FRED 지표 조회 ({query.series})"
                try:
                    if cached_reader is not None:
                        read_cache[key] = await cached_reader(query)
                    elif verified_fred and isinstance(query, FredQuery):
                        read_cache[key] = await read_tool(name, lambda: _read_verified_fred(reader, query))
                    else:
                        read_cache[key] = await read_tool(name, lambda: reader(query))
                except (ResearchCanvasDataError, PriceProviderError) as error:
                    read_cache[key] = {"error": str(error)}
                    if isinstance(error, SecLocalDataMissing):
                        read_cache[key]["localMissing"] = True
            return read_cache[key]

        followup_brief = ""

        async def answer_from_canvas(target_ids: list[str]) -> str:
            targets = []
            evidence_budget = 32_000
            for block_id in target_ids[:4]:
                block = context.get(block_id)
                if block is None:
                    continue
                target = _context_summary(block)
                statement = getattr(block, "statement", None)
                relevant = reachable_statements(current, statement)
                program = bounded_program(relevant, block.program)
                if program:
                    target["program"] = program
                parent = context.get(getattr(block, "parentId", None) or "")
                parent_statement = getattr(parent, "statement", None) or ""
                sources = source_links(relevant, current.get(parent_statement))
                if sources:
                    target["sourceLinks"] = sources
                state = request.state or {}
                active_state = related_state(relevant, state)
                current_text = rich_text_excerpt(relevant, request.richTextState or {})
                if current_text is not None:
                    target["currentRichText"] = current_text
                if active_state:
                    target["state"] = active_state
                observed, evidence_budget = displayed_evidence(
                    relevant, getattr(block, "evidence", []), evidence_budget
                )
                if observed:
                    target["displayedEvidence"] = observed
                targets_rsi = re.search(
                    rf"ResearchCanvasRsi\(\w+,(\${NAME})\)",
                    "\n".join(relevant.values()),
                )
                query = block.query
                if query and not block.queryIsCurrent:
                    query = _visible_query(query, relevant, state)
                if query and not observed:
                    try:
                        target["activeQuery"] = _context_summary(
                            CanvasBlock(id=block.id, title=block.title, query=query)
                        )["query"]
                        period = (
                            _state_binding(relevant, state, targets_rsi[1])
                            if targets_rsi
                            else None
                        )
                        if (
                            isinstance(query, PriceQuery)
                            and isinstance(period, int)
                            and 2 <= period <= 50
                        ):
                            result = await read(
                                query.model_copy(update={"instances": "[]"})
                            )
                            if result.get("bars"):
                                target["displayedRsi"] = {
                                    "period": period,
                                    "latest": rsi_observations(result, period)[-12:],
                                }
                        else:
                            result = await read(query)
                        target["observations"] = (
                            result if "error" in result else _bounded_evidence(result)
                        )
                    except ValueError:
                        target["observations"] = {
                            "error": "조회 조건을 확인할 수 없습니다."
                        }
                targets.append(target)
            status("캔버스의 근거를 바탕으로 답변을 작성하고 있습니다.")
            response = await active_model.ainvoke(
                [
                    SystemMessage(content=ANSWER_PROMPT),
                    HumanMessage(
                        content=_literal(
                            {
                                "question": request.question,
                                "canvas": [
                                    {
                                        key: item[key]
                                        for key in (
                                            "id",
                                            "title",
                                            "parentId",
                                            "x",
                                            "y",
                                            "w",
                                            "h",
                                        )
                                        if key in item
                                    }
                                    for item in normalized["canvas"]
                                ],
                                "targets": targets,
                                "freshResearch": followup_brief,
                                **skill_context,
                                "history": normalized.get("history", []),
                                "quote": normalized.get("quote"),
                            }
                        )
                    ),
                ]
            )
            return response.text

        async def validate(parts: dict[str, str], *, new_program: bool = False):
            program = render(parts)
            if len(program.encode("utf-16-le", errors="surrogatepass")) // 2 > MAX_CANVAS_PROGRAM_LENGTH:
                raise validation_failure(program, [])
            errors = (new_canvas_item_errors(program) if new_program else []) or await check(program)
            if BLOCK_LIMIT_MESSAGE in errors:
                raise CanvasBlockLimitError(BLOCK_LIMIT_MESSAGE)
            if errors:
                raise validation_failure(program, errors)

        async def stage(
            parts: dict[str, str], children: list[str], lines: list[str], *, allow_repair: bool = False,
        ) -> str:
            new_content = "\n".join(lines)
            if errors := new_canvas_item_errors(new_content):
                raise validation_failure(new_content, errors)
            delta = append_children(parts, children) + "\n" + new_content
            additions = statements(delta)
            if (set(additions) - {"root"}) & set(parts):
                raise ValueError("기존 리서치 캔버스 선언과 이름이 충돌합니다.")
            next_program = {**parts, **additions}
            try:
                await validate(next_program)
            except CanvasProgramValidationError as error:
                if agent_edit is not None or not allow_repair or not error.retryable:
                    raise
                status("추가할 화면의 형식을 확인해 한 번 수정하고 있습니다.")
                additions = await repair_additions(parts, additions, error, active_model, check)
                delta = render(additions)
            parts.update(additions)
            return delta

        def emit_patch(program: str, *, blocks=None, selected_ids=None, state_changes=None):
            patch = {"type": "patch", "program": program}
            if blocks:
                patch["blocks"] = blocks
            if selected_ids:
                patch["selectedIds"] = selected_ids
            if state_changes:
                patch["state"] = state_changes
            writer(patch)
            patches.append(patch)

        def complete(
            answer: str, inline_chat_program: str | None = None,
        ) -> dict:
            if answer:
                event = {"type": "answer", "message": answer}
                if inline_chat_program:
                    event["program"] = inline_chat_program
                writer(event)
            return _turn_result(patches, answer, inline_chat_program)

        async def edit_blocks(target_ids: list[str]) -> None:
            status("요청한 블록의 수정안을 작성하고 있습니다.")
            targets = {
                canvas[block_id].statement for block_id in target_ids
                if block_id in canvas and canvas[block_id].statement in current
                and canvas[block_id].statement != "root"
            }
            if len(targets) != len(target_ids):
                raise ValueError("수정할 캔버스 선언이 필요합니다.")
            protected = {
                block.statement for block in canvas.values() if block.statement
            }
            editable = editable_bindings(current, targets)
            rich_state = request.richTextState or {}
            messages = [
                SystemMessage(content=load_openui_catalog() + "\n" + EDIT_PROMPT),
                HumanMessage(
                    content=_literal(
                        {
                            "question": request.question,
                            "targetDeclarations": sorted(targets),
                            **skill_context,
                            "editableRichTextBindings": sorted(editable),
                            "richTextState": {
                                binding: rich_state[binding].model_dump(exclude_none=True)
                                for binding in sorted(editable) if binding in rich_state
                            },
                            "references": reference_context or [
                                _context_summary(context[block_id]) for block_id in request.reference_ids if block_id in context
                            ],
                            "turnContext": original_question,
                            "quote": normalized.get("quote"),
                            "program": request.program,
                            "state": request.state,
                            "observations": {
                                key: _bounded_evidence(item["payload"])
                                for key, item in (observed or {}).items()
                            },
                        }
                    )
                ),
            ]
            last_error = None
            for _ in range(1 if agent_edit is not None else 2):
                ensure_edit_budget()
                schema = RichTextEdit if editable else GeneratedUI
                response = agent_edit["replacement"] if agent_edit is not None else (
                    await active_model.with_structured_output(schema, method="function_calling", strict=False).ainvoke(messages)
                )
                try:
                    proposal = schema.model_validate(response)
                except ValidationError as error:
                    last_error = error
                    messages.append(HumanMessage(content=(
                        "Return a complete program and valid richTextChanges if needed. "
                        "Each document must contain only paragraphs or level 3 headings, "
                        "text and optional bold marks."
                    )))
                    continue
                try:
                    patch = scoped_patch(proposal.program, current, targets, protected)
                    if any(editor_bindings(patch[name]) != editor_bindings(current[name]) for name in patch):
                        raise ValueError("기존 리치 텍스트 편집기와 바인딩을 유지해야 합니다.")
                    state_changes = {}
                    if isinstance(proposal, RichTextEdit) and proposal.richTextChanges:
                        merged_bindings = editable_bindings({**current, **patch}, targets)
                        for change in proposal.richTextChanges:
                            if change.binding not in (editable & merged_bindings) or change.binding in state_changes:
                                raise ValueError("대상 편집기의 문서만 수정할 수 있습니다.")
                            state_changes[change.binding] = change.document.model_dump(exclude_none=True)
                    if editable and patch == {name: current[name] for name in targets} and not state_changes:
                        raise ValueError("대상 블록이나 리치 텍스트에 변경 사항이 필요합니다.")
                    await validate({**current, **patch})
                except ValueError as error:
                    if isinstance(error, CanvasBlockLimitError) or (
                        isinstance(error, CanvasProgramValidationError) and not error.retryable
                    ):
                        raise
                    last_error = error
                    messages.append(
                        HumanMessage(
                            content=_literal(
                                {
                                    "task": "Repair the patch with exactly the target declaration names. Keep existing named children.",
                                    "error": str(error),
                                    "invalidPatch": proposal.program,
                                    **(error.model_payload() if isinstance(error, CanvasProgramValidationError) else {}),
                                }
                            )
                        )
                    )
                    continue
                emit_patch("\n".join(patch.values()), selected_ids=target_ids, state_changes=state_changes)
                return
            if isinstance(last_error, CanvasProgramValidationError):
                raise last_error
            raise ValueError("대상 선언의 수정안을 검증하지 못했습니다.")

        selected_ids = request.selectedIds or []
        new_canvas = (
            not (current or context or selected_ids) and request.contextMode != "answer"
        )
        use_shortcuts = new_canvas and not skill_messages
        template_id = (
            CANVAS_TEMPLATE_QUESTIONS.get(request.question.strip())
            if use_shortcuts and not request.history and not request.quote and prepared_edit is None
            else None
        )
        if template_id:
            snapshot = (
                await read_tool("OECD 원자료와 FRED 월별 CLI 비교", cli_comparison)
                if template_id == "business-cycle" else None
            )
            panels, answer, inline = _template_panels(template_id, snapshot)
            if template_id in STARTER_TEMPLATES:
                status("선택한 예제의 패널을 구성하고 있습니다.")
            if inline:
                await validate(statements(inline), new_program=True)
            for children, lines, blocks in panels:
                emit_patch(await stage(current, children, lines), blocks=blocks)
            if inline:
                writer({"type": "answer", "message": answer, "program": inline})
                return _turn_result(patches, answer, inline)
            return complete(answer)

        # Reuse the exact verified snapshot selected by edit_canvas, without another model/data read.
        revenue_snapshot = None
        if prepared_edit == "create" and new_canvas and observed and len(observed) == 1:
            payload = next(iter(observed.values()))["payload"]
            if payload.get("evidenceKind") == "quarterly_revenue" and payload.get("rows"):
                revenue_snapshot = payload
        quarterly_revenue = (
            requested_quarterly_revenue(original_question or request.question, request.ticker)
            if ((use_shortcuts and prepared_edit is None) or revenue_snapshot) and not request.quote
            else None
        )
        if quarterly_revenue and revenue_snapshot and revenue_snapshot.get("ticker") != quarterly_revenue[0]:
            quarterly_revenue = None
        if quarterly_revenue:
            ticker, count = quarterly_revenue
            snapshot = revenue_snapshot or await read(SecQuarterQuery(ticker=ticker, metric="revenue", quarters=count))
            panels, coverage = quarterly_revenue_panels(ticker, count, snapshot)
            metadata = _source_metadata(snapshot)
            # A fallback snapshot can contain another metric with a later filing date.
            if snapshot.get("freshnessNote"):
                metadata.pop("asOf", None)
                metadata.pop("sourceUrl", None)
            table_only = re.search(r"표만|\btable only\b", original_question or request.question, re.IGNORECASE)
            for panel_title, items in panels[:1] if table_only else panels:
                name = f"panel_{uuid4().hex[:10]}"
                card = f"{name} = Card([Title({_literal(panel_title)}),{','.join(items)}])"
                delta = await stage(current, [name], [card])
                emit_patch(delta, blocks=[{**metadata, "statement": name, "title": panel_title}])
            if len(panels) == 1:
                return complete(f"{ticker} 분기 매출 자료를 확인하지 못했어요. {coverage}")
            if table_only:
                return complete(f"{ticker} 분기 매출 표를 캔버스에 정리했어요. {coverage}")
            return complete(f"{ticker} 분기 매출 표와 추이 차트, 공시 출처를 캔버스에 정리했어요. {coverage}")

        ttm_symbol = requested_ttm_per(original_question or request.question)
        ttm_inputs = observed_ttm_inputs(ttm_symbol, observed or {}) if prepared_edit == "create" else None
        if ((use_shortcuts and prepared_edit is None) or ttm_inputs) and not request.quote:
            net_income = None if ttm_inputs else requested_quarterly_net_income(request.question, request.ticker)
            if net_income or ttm_symbol:
                if net_income:
                    ticker, count = net_income
                    snapshot = await read(SecQuarterQuery(ticker=ticker, metric="netIncome", quarters=count))
                    items, summary = quarterly_net_income_panel(snapshot, count)
                    title = f"{ticker} 분기 연결 순이익"
                else:
                    if ttm_inputs:
                        price, snapshot = ttm_inputs
                    else:
                        price = await read(ClosingPriceQuery(ticker=ttm_symbol, count=2))
                        try:
                            through = date.fromisoformat(price["as_of"])
                        except (KeyError, TypeError, ValueError):
                            through = None
                        snapshot = await read(SecQuarterQuery(
                            ticker=ttm_symbol, metric="dilutedEps", quarters=4, through=through,
                        ))
                    items, summary = ttm_per_panel(price, snapshot)
                    title = f"{ttm_symbol} TTM PER · 종가와 분기 희석 EPS"
                name = f"panel_{uuid4().hex[:10]}"
                card = f"{name} = Card([Title({_literal(title)}),{','.join(items)}])"
                delta = await stage(current, [name], [card])
                emit_patch(delta, blocks=[{"statement": name, "title": title}])
                return complete(summary)

        verified_request = (
            verified_observation_request(request.question)
            if use_shortcuts and prepared_edit is None and request.contextMode != "answer"
            and not request.quote else None
        )
        if verified_request == "global_liquidity" and researcher is not None:
            # An explicitly supplied comparative study can include more sources and transformations.
            verified_request = None
        active_model = None if verified_request or agent_edit is not None else connected_model or model or ModelSettings.from_env().build()
        if request.quote and request.contextMode != "auto":
            return complete(await answer_from_canvas([request.quote.id]))

        normalized["newCanvas"] = new_canvas
        user_question = original_question or request.question
        prompt_selection = select_prompt_profiles(user_question)
        has_sec_graph_observations = any(
            item["payload"].get("evidenceKind") == "sec_filing_graph"
            for item in (observed or {}).values()
        )

        if (
            prepared_edit == "create"
            and agent_edit is None
            and not skill_messages
            and not has_sec_graph_observations
            and new_canvas
            and (prompt_selection.primary, prompt_selection.scope) == ("filings", "broad")
            and (payload := select_filing_evidence(user_question, observed or {}))
        ):
            status("공시 원문과 비교 지표를 바탕으로 캔버스를 작성하고 있습니다.")
            try:
                interpretation = await write_filing_brief(active_model, user_question, payload, prompt_selection)
            except Exception as error:  # noqa: BLE001
                log_failure("filing_interpretation_failed", error_type=type(error).__name__)
                interpretation = None
            names, lines, blocks = [], [], []
            filing = payload["filing"]
            for panel in filing_report_blocks(payload, interpretation, user_question):
                name = f"filing_{uuid4().hex[:10]}"
                names.append(name)
                if panel.is_narrative:
                    binding, body = rich_text_block(name, panel.title, panel.body)
                    lines.extend([binding, f"{name} = {body}"])
                else:
                    lines.append(f"{name} = Card([Title({_literal(panel.title)}),{panel.body}])")
                blocks.append({"statement": name, "title": panel.title, "asOf": filing["reportDate"],
                               "source": "SEC EDGAR", "sourceUrl": filing["sourceUrl"]})
            emit_patch(await stage(current, names, lines), blocks=blocks)
            return complete(interpretation.lead if interpretation else "공시 원문과 확인된 비교 지표를 정리했습니다.")

        brief = ""
        observations = {}
        commodity = (
            _simple_commodity_request(original_question or request.question)
            if use_shortcuts or (prepared_edit == "create" and new_canvas)
            else None
        )
        if commodity:
            for children, lines in commodity_prices(*commodity):
                emit_patch(await stage(current, children, lines))
            return complete(commodity_completion(*commodity))

        market_plan = (
            _market_chart_plan(request.question, request.ticker) if use_shortcuts else None
        )
        company_ticker = _company_introduction_ticker(request.question) if use_shortcuts else None
        if prepared_edit == "update":
            plan = Plan(edit_selected=True, edit_ids=edit_target_ids or [])
        elif prepared_edit:
            observations = observed or {}
            normalized["availableObservations"] = observation_catalog(observations)
            if existing_queries:
                normalized["existingQueries"] = {
                    name: query.model_dump(exclude_none=True) for name, query in existing_queries.items()
                }
            if agent_edit is not None:
                plan = Plan(panels=[AgentPanel.model_validate(panel) for panel in agent_edit["panels"]])
            else:
                plan = await _plan_turn(
                    active_model, normalized, observations, panel_destination="inline" if prepared_edit == "inline" else "canvas",
                    selection=prompt_selection if has_sec_graph_observations else None,
                )
            if agent_edit is None and prepared_edit == "create" and len(plan.panels) == 1:
                panel = plan.panels[0]
                intent = f"{request.question} {original_question or ''}"
                references = set(re.findall(rf"(?<![\w$]){NAME}(?!\w)", intent)) & existing_queries.keys()
                reference = panel.query_ref or (next(iter(references)) if len(references) == 1 else None)
                if reference:
                    updates = {"type": "visual", "query_ref": reference}
                    if re.search(r"표|\btable\b", intent, re.IGNORECASE):
                        updates["plot"] = "table"
                        recent = re.search(r"(?:최근|최신|latest|last)\s*(\d{1,3})", intent, re.IGNORECASE)
                        if recent and 1 <= int(recent[1]) <= 100:
                            updates["limit"] = int(recent[1])
                    plan.panels[0] = panel.model_copy(update=updates)
            plan.edit_selected = plan.explain_canvas = False
            plan.inline = prepared_edit == "inline"
            plan.add_to_canvas = not plan.inline
        elif verified_request in FRED_CHART_SERIES or verified_request == "fred_single":
            if verified_request == "fred_single":
                code = single_fred_series(request.question)
                if code is None:
                    raise ValueError("FRED 계열을 확인할 수 없습니다.")
                series = {code: FRED_CATALOG.get(code, "FRED").split(";")[0]}
            else:
                series = FRED_CHART_SERIES[verified_request]
            snapshots = await asyncio.gather(*(read(FredQuery(series=code), verified_fred=True) for code in series))
            brief = verified_fred_summary(verified_request, dict(zip(series, snapshots, strict=True)))
            plan = Plan(
                panels=[
                    PanelPlan(type="fred", title=title, series=code, fred_display="chart_and_table")
                    for code, title in series.items()
                ],
                synthesize_evidence=verified_request in {"cost_pass_through", "global_liquidity"},
            )
        elif verified_request:
            observations = await read_verified_observations(verified_request, read_tool)
            brief = verified_observation_summary(verified_request, observations)
            panels = verified_observation_views(verified_request, observations, PanelPlan)
            plan = Plan(panels=panels, answer=brief, synthesize_evidence=verified_request == "liquidity")
        elif company_ticker:
            plan = Plan(overview_ticker=company_ticker)
        elif market_plan:
            plan = market_plan
        elif request.contextMode == "answer" and (selected_ids or len(context) == 1):
            plan = Plan(explain_canvas=True)
        else:
            status("질문을 해석하고 리서치 범위를 정하고 있습니다.")
            if new_canvas:
                investigation = await active_researcher(
                    active_model, request.question, request.ticker, read, status, **research_options
                )
                brief = investigation.brief
                observations = investigation.observations
                normalized["availableObservations"] = observation_catalog(observations)
                normalized["researchBrief"] = brief
                normalized["consultedQueries"] = [query.model_dump(exclude_none=True)
                                                   for query in consulted]
            plan = await _plan_turn(active_model, normalized, observations, selection=prompt_selection)
            fresh_requested = fresh_observations_requested(request.question)
            if current and (plan.research_followup or fresh_requested) and not plan.edit_selected:
                context_prompt = _literal({
                    "question": request.question,
                    "existingViews": [
                        {key: value for key, value in _context_summary(block).items()
                         if key in ("title", "asOf", "query", "source", "sourceUrl")}
                        for block in list(context.values())[:30]
                    ],
                    "canvasControls": request.state or {},
                    "retrievalDateUTC": datetime.now(UTC).date().isoformat(),
                    "previousTurns": normalized.get("history", [])[-4:],
                })
                investigation = await active_researcher(
                    active_model, context_prompt, request.ticker, read, status, **research_options
                )
                followup_brief = brief = investigation.brief
                observations = investigation.observations
                normalized["availableObservations"] = observation_catalog(observations)
                normalized["researchBrief"] = brief
                normalized["consultedQueries"] = [query.model_dump(exclude_none=True) for query in consulted]
                verified_refresh = source_refresh_summary(request.program or "", observations) if fresh_requested else ""
                if verified_refresh and not plan.add_to_canvas:
                    return complete(verified_refresh)
                try:
                    plan = await _plan_turn(active_model, normalized, observations, selection=prompt_selection)
                except (OutputParserException, ValidationError):
                    if verified_refresh or (fresh_requested and observations and followup_brief):
                        return complete(verified_refresh or followup_brief)
                    raise
            if new_canvas or followup_brief:
                plan.panels = reconcile_views(request.question, plan.panels, observations)
            if new_canvas and plan.overview_ticker and any(isinstance(q, FredQuery) for q in consulted):
                # A company profile would discard the researched macro comparisons.
                plan.overview_ticker = None
                if not plan.panels:
                    for query in consulted:
                        if isinstance(query, FredQuery):
                            plan.panels.append(PanelPlan(type="fred", title=query.series,
                                                        series=query.series, fred_display="chart"))
                        elif isinstance(query, PriceQuery):
                            plan.panels.append(PanelPlan(type="price", title=query.ticker,
                                                        ticker=query.ticker, interval=query.interval,
                                                        count=query.count))
                        if len(plan.panels) == 8:
                            break

        plan.panels = combine_scenarios(plan.panels)
        reference_ids = request.reference_ids
        edit_ids = plan.edit_ids
        can_edit = (
            plan.edit_selected
            and bool(edit_ids)
            and len(edit_ids) <= 8
            and len(edit_ids) == len(set(edit_ids))
            and set(edit_ids).issubset(canvas)
        )
        can_append = (
            plan.add_to_canvas and bool(plan.panels) and not plan.edit_selected
        )
        answer_only = (
            request.contextMode == "answer"
            or plan.explain_canvas
            or plan.inline
            or (bool(reference_ids) and not can_edit and not can_append)
        )

        panel_notes: list[str] = []
        graph_context = _sec_graph_render_context(observations)
        overview_ticker = _company_introduction_ticker(original_question or "") if prepared_edit == "create" else None
        verified_ttm_symbols = _verified_ttm_symbols(observations)

        async def generate_panels(parts: dict[str, str], *, emit: bool) -> list[dict]:
            return await _render_panels(
                parts,
                emit=emit,
                plan=plan,
                observations=observations,
                request=request,
                read=read,
                status=status,
                stage=stage,
                emit_patch=emit_patch,
                check=check,
                active_model=active_model,
                visual_program=_visual_program,
                existing_queries=existing_queries,
                verified_ttm_symbols=verified_ttm_symbols,
                panel_notes=panel_notes,
                brief=brief,
                original_question=original_question,
                reference_context=reference_context,
                graph_context=graph_context,
                verified_request=verified_request,
                rendered_prices=rendered_prices,
                scenario_bindings=scenario_bindings,
                overview_ticker=overview_ticker,
                agent_edit=agent_edit,
            )

        async def synthesize(evidence: list[dict]) -> bool:
            if not evidence:
                return False
            # A short price + RSI request has no other sources to reconcile.
            if all(item.get("query", {}).get("type") == "price" for item in evidence):
                summaries = [
                    f"{item['query']['ticker']} · {describe_rsi(sample['rsi'])}"
                    for item in evidence
                    if (sample := item["observationSample"]).get("rsi")
                ]
                if summaries and all(not item["observationSample"].get("indicators") for item in evidence):
                    await append_summary("\n\n".join(summaries))
                    return True
            status("조회한 자료를 비교하고 해석하고 있습니다.")
            try:
                response = await active_model.ainvoke(
                    [
                        SystemMessage(content=SYNTHESIS_PROMPT),
                        HumanMessage(
                            content=_literal(
                                {"question": request.question, "panels": evidence}
                            )
                        ),
                    ]
                )
            except Exception as error:  # noqa: BLE001
                logger.warning(
                    "Research Canvas evidence synthesis failed: %s", type(error).__name__
                )
                return False
            synthesis = response.text.strip()[:2400]
            if synthesis:
                await append_summary(synthesis)
            return bool(synthesis)

        async def append_summary(synthesis: str) -> None:
            stamp = datetime.now(UTC).isoformat()
            title = "근거 및 해석"
            name = "researchSummary"
            if name in current or f"${name}_document" in current:
                name = f"researchSummary_{uuid4().hex[:10]}"
            binding, body = rich_text_block(name, title, synthesis)
            delta = await stage(current, [name], [binding, f"{name} = {body}"])
            emit_patch(
                delta,
                blocks=[{
                    "statement": name,
                    "title": title,
                    "analysisAt": stamp,
                }],
            )

        if plan.panels and all(p.type == "observation" and (p.plot == "contribution" or observations.get(p.observation_id or "", {}).get("tool") in ("read_offshore_usd_credit", "compare_monthly_series", "analyze_derived_series")) for p in plan.panels):
            notes = [observations.get(p.observation_id or "", {}).get("payload", {}).get("scopeNote") for p in plan.panels]
            if all(notes):
                brief = "\n\n".join(dict.fromkeys(notes))
        fiscal_only = bool(plan.panels) and all(
            requested_fiscal_view(request.question, panel.fiscal_view)
            and (panel.type == "sec" or (panel.type == "visual" and panel.data_source == "sec"))
            for panel in plan.panels
        )
        answer = plan.answer
        inline_chat_program = None
        added_interpretation = False
        if answer_only:
            targets = reference_ids or list(dict.fromkeys(plan.context_ids))
            if not targets and len(context) == 1:
                targets = list(context)
            answer = plan.answer if prepared_edit else await answer_from_canvas(targets)
            if plan.inline and plan.panels:
                inline_parts: dict[str, str] = {}
                await generate_panels(inline_parts, emit=False)
                inline_chat_program = render(inline_parts)
            elif selected_ids and not request.quote:
                inline_chat_program = (
                    'root = Col([explanation],3)\nexplanation = Card([Title("선택 블록 해설"),Markdown('
                    + _literal(answer)
                    + ")])"
                )
                await validate(statements(inline_chat_program), new_program=True)
        elif can_edit:
            await edit_blocks(edit_ids)
            titles = ", ".join(f"‘{canvas[block_id].title}’" for block_id in edit_ids)
            answer = f"캔버스에서 {titles} 블록을 요청에 맞춰 수정했어요."
        elif plan.overview_ticker and not plan.panels and not (set(current) - {"root"}):
            status("기업 소개와 재무·시장 데이터 패널을 준비하고 있습니다.")
            ticker = plan.overview_ticker.upper()
            sec_query = SecQuery(ticker=ticker, overview=True)
            price_query = PriceQuery(ticker=ticker)
            sec, price = await asyncio.gather(read(sec_query), read(price_query))
            metadata = {
                name: {
                    "statement": name,
                    "title": title,
                    "query": sec_query.model_dump(),
                    **_source_metadata(sec),
                }
                for name, title in [
                    ("segments", "사업부별 연간 매출"),
                    ("segmentChart", "사업부별 연간 매출 차트"),
                    ("fundamentals", "최근 실적"),
                    ("fundamentalCard", "최근 실적"),
                    ("recent", "최근 연결 실적"),
                    ("trend", "연간 매출과 영업이익률"),
                    ("filings", "연간 실적 근거 공시"),
                ]
            }
            metadata.update(
                {
                    name: {
                        "statement": name,
                        "title": "가격·거래량",
                        "query": price_query.model_dump(),
                        **_source_metadata(price),
                    }
                    for name in ["market", "marketQuery", "marketChart"]
                }
            )
            for children, lines in company_overview(ticker, sec):
                delta = await stage(current, children, lines)
                names = statements(delta)
                emit_patch(
                    delta,
                    blocks=[item for name, item in metadata.items() if name in names],
                )
            answer = f"캔버스에 {ticker}의 기업 소개, 최근 공시 실적, 가격·거래량 패널을 정리했어요."
            if sec.get("status") == "unavailable" or sec.get("error"):
                answer += " 공시 자료를 불러오지 못했어요. 최근 실적 패널에서 다시 조회할 수 있어요."
        elif plan.panels:
            if brief and plan.synthesize_evidence and not fiscal_only:
                await append_summary(brief)
                added_interpretation = True
            evidence = await generate_panels(current, emit=True)
            if new_canvas and plan.synthesize_evidence and not added_interpretation and not fiscal_only:
                added_interpretation = await synthesize(evidence)
            if len(panel_notes) == 1:
                answer = f"캔버스에 {panel_notes[0]}"
            else:
                answer = "캔버스에 다음 내용을 정리했어요.\n\n" + "\n".join(
                    f"• {note}" for note in panel_notes
                )

        if added_interpretation:
            answer += "\n\n조회 결과를 해석한 내용은 ‘근거 및 해석’에서 볼 수 있어요."
        if brief and plan.panels and not answer_only and not can_edit and not fiscal_only:
            finding = brief if verified_request in {"cost_pass_through", "global_liquidity", "inflation_expectations", "drawdowns", "vix", "wti", "fred_single"} else research_lead(brief)
            if finding and finding not in answer:
                answer = f"{finding}\n\n{answer}".strip()
        elif not prepared_edit and current and not patches and not answer_only and not can_edit:
            # A planning message cannot by itself perform a mutation or fetch.
            answer = await answer_from_canvas(plan.context_ids or list(context)[:4])
        if request.program and fresh_observations_requested(request.question):
            verified_dates = source_refresh_summary(request.program, observations)
            if verified_dates:
                answer = verified_dates
        return complete(answer, inline_chat_program)

    async def run_connected_canvas(
        state: ResearchCanvasState, request: Request, document: dict, writer, *,
        skill_messages=(), defer=False, sec_pilot=False, agent_runtime=None,
    ):
        active_model = None if agent_runtime else model or ModelSettings.from_env().build()
        staged = document
        inline_program = None
        applied: list[dict] = []
        preview: list[dict] = []
        last_rejection = None
        staged_operations = None
        staged_prices: dict[str, dict] = {}
        staged_template = None
        staged_template_summary = ""
        preserved_rejection = False
        reference_ids = request.reference_ids
        lock = asyncio.Lock()
        responses: dict[tuple[type, str], dict] = {}
        locks: dict[tuple[type,str],asyncio.Lock] = {}
        sec_response_keys: dict[str, set[tuple[type, str]]] = {}

        def invalidate_sec(ticker: str) -> None:
            for key in sec_response_keys.pop(ticker, set()):
                responses.pop(key, None)

        async def lookup(query: ResearchCanvasQuery) -> dict:
            key = (type(query), query.model_dump_json())
            if isinstance(query, SecQuery):
                ticker = sec_collection_ticker(query.ticker)
                sec_response_keys.setdefault(ticker, set()).add(key)
            async with locks.setdefault(key,asyncio.Lock()):
                if key not in responses:
                    try:
                        responses[key] = await reader(query)
                    except (ResearchCanvasDataError, PriceProviderError) as error:
                        responses[key] = {"error": str(error)}
                        if isinstance(error, SecLocalDataMissing):
                            responses[key]["localMissing"] = True
                return responses[key]

        scenario_bindings = {}

        async def generate_edit(operation, candidate, sources, evidence, rendered_prices):
            if "basic_overview" in evidence:
                return {"patches": [introduction_patch(evidence)]}
            block_ids = {block["id"] for block in candidate["blocks"]}
            generated = _draft_request({
                **state, "selectedIds": [block_id for block_id in reference_ids if block_id in block_ids],
                "quote": None, "contextMode": "auto", "question": operation["instruction"][:2000],
            }, candidate)
            destination = "inline" if operation.get("destination") == "inline" else operation["kind"]
            update = await execute(
                generated, lambda event: writer(event) if event["type"] == "status" else None,
                prepared_edit=destination, observed=evidence, connected_model=active_model,
                cached_reader=lookup, original_question=request.question, edit_target_ids=sources,
                reference_context=references, skill_messages=skill_messages, rendered_prices=rendered_prices,
                agent_edit=operation if agent_runtime else None, scenario_bindings=scenario_bindings,
            )
            return update["result"]

        answer_only = request.contextMode == "answer" or (request.quote and request.contextMode != "auto")

        valuation_chat_only = answer_only or bool(re.search(
            r"(?:채팅|대화|답변|텍스트)(?:으로|에서|에|로)?만|캔버스(?:에|는)?\s*(?:없이|만들지|추가하지)|"
            r"\b(?:chat only|only in chat|without (?:a |the )?canvas)\b", request.question, re.IGNORECASE,
        ))

        async def edit_canvas(operations: list[dict], observations: dict) -> dict:
            nonlocal staged, inline_program, applied, preview, last_rejection, staged_operations, preserved_rejection
            async with lock:
                if valuation_chat_only and any(o.get("tool") == "calculate_valuation" for o in observations.values()) and any(
                    op.get("destination") != "inline" for op in operations
                ):
                    return {"status": "rejected", "code": "answer_only", "retryable": True,
                            "message": "요청에 따라 계산 결과를 채팅에만 표시하세요."}
                if agent_runtime and answer_only and not (
                    len(operations) == 1 and operations[0].get("destination") == "inline"
                ):
                    return {"status": "rejected", "code": "answer_only", "retryable": True,
                            "message": "이 턴은 채팅 답변 또는 인라인 시각화만 지원합니다."}
                if applied or inline_program:
                    if operations == staged_operations:
                        return {"status": "staged", "operations": applied, "alreadyStaged": True}
                    preserved_rejection = True
                    return {"status": "rejected", "code": "edit_already_staged", "retryable": False,
                            "preservedStaged": True, "message": "먼저 검증한 편집을 유지했습니다. 이후의 별도 편집은 적용하지 않았습니다."}
                try:
                    scenario_bindings.clear()
                    batch = await stage_edit_batch(
                        document, operations, observations, generate=generate_edit,
                        validate=stage_draft_edits, turn_id=state.get("turnId"),
                        patches_only=bool(agent_runtime and state.get("canvasDocument") is None),
                    )
                except ValueError as error:
                    last_rejection = str(error)
                    if isinstance(error, CanvasProgramValidationError):
                        return {"status": "rejected", "message": last_rejection,
                                "code": error.code, "retryable": error.retryable,
                                "diagnostics": error.model_payload()}
                    return {"status": "rejected", "message": last_rejection,
                            "code": "block_limit" if isinstance(error, CanvasBlockLimitError) else "edit_rejected",
                            "retryable": isinstance(error, RetryableAgentEditError)}

                staged_operations = operations
                staged_prices.update(batch.rendered_prices)
                if batch.inline_program:
                    inline_program = batch.inline_program
                    return {"status": "staged", "destination": "inline", **batch.price_details()}
                staged = batch.document
                applied = batch.completed
                preview = batch.preview
                last_rejection = None
                return {"status": "staged", "operations": applied, **batch.price_details()}

        async def stage_canvas_template(template_id: CanvasTemplateId) -> dict:
            nonlocal staged, inline_program, applied, preview, last_rejection
            nonlocal staged_template, staged_template_summary, preserved_rejection
            async with lock:
                if staged_template == template_id:
                    return {"status": "staged", "templateId": template_id, "alreadyStaged": True}
                if applied or inline_program:
                    preserved_rejection = True
                    return {"status": "rejected", "code": "edit_already_staged", "retryable": False,
                            "message": "먼저 검증한 편집을 유지했습니다."}
                if document["blocks"]:
                    return {"status": "rejected", "code": "template_requires_empty_canvas", "retryable": False,
                            "message": "빈 캔버스에서 예제를 시작해 주세요."}
                try:
                    ensure_edit_budget()
                    snapshot = await cli_comparison() if template_id == "business-cycle" else None
                    panels, summary, inline = _template_panels(template_id, snapshot)
                    if inline and (errors := new_canvas_item_errors(inline) or await check(inline)):
                        raise validation_failure(inline, errors)
                    current = {}
                    patches = []
                    for children, lines, blocks in panels:
                        new_content = "\n".join(lines)
                        if errors := new_canvas_item_errors(new_content):
                            raise validation_failure(new_content, errors)
                        delta = append_children(current, children) + "\n" + new_content
                        current.update(statements(delta))
                        patch = {"type": "patch", "program": delta}
                        if blocks:
                            patch["blocks"] = blocks
                        patches.append(patch)
                    candidate = await stage_draft_edits(document, [{"kind": "create", "patches": patches}], [])
                except ValueError as error:
                    last_rejection = str(error)
                    return {"status": "rejected", "code": "template_rejected", "retryable": False,
                            "message": last_rejection}
                staged = candidate
                staged_template = template_id
                staged_template_summary = summary
                applied = [{"kind": "create", "createdBlockIds": [block["id"] for block in candidate["blocks"]]}]
                preview = patches
                inline_program = inline
                last_rejection = None
                return {"status": "staged", "templateId": template_id, "summary": summary, "operations": applied}

        declarations = statements(request.program) if request.program else {}
        canvas_blocks = {block.id: block for block in (request.blocks or [])} if agent_runtime else {}
        for block in request.canvas or []:
            legacy = canvas_blocks.get(block.id)
            if legacy and legacy.program and not block.program:
                block = block.model_copy(update={"program": legacy.program})
            canvas_blocks[block.id] = block
        references = []
        evidence_budget = 16_000
        for block in canvas_blocks.values():
            if block.id not in reference_ids:
                continue
            related = reachable_statements(declarations, getattr(block, "statement", None))
            evidence, evidence_budget = displayed_evidence(related, getattr(block, "evidence", []), evidence_budget)
            current_text = rich_text_excerpt(related, request.richTextState or {})
            references.append({
                "blockId": block.id,
                "title": block.title,
                "program": bounded_program(related, block.program)[:4000],
                "state": related_state(related, request.state or {}),
                **({"currentRichText": current_text} if current_text is not None else {}),
                "displayedEvidence": evidence,
                **({"activeQuery": _context_summary(block)["query"]} if block.query else {}),
            })
        canvas = {
            "newCanvas": not request.program,
            "selectedIds": reference_ids,
            "blocks": [_context_summary(block) for block in canvas_blocks.values()],
            "references": references,
            "history": [message.model_dump() for message in (request.history or [])[-6:]],
            **({"quote": request.quote.model_dump()} if request.quote else {}),
            **({"answerOnly": True} if agent_runtime and answer_only else {}),
        }

        if request.program and re.search(r"순부채|순현금|설비투자|유입|반복|WACC|할인율", request.question, re.I):
            canvas["_inputTurns"] = [
                turn["question"][:4000]
                for turn in project_conversation({**state, "canvasDocument": document})[-12:]
                if turn.get("status") in (None, "complete") and turn.get("question")
            ]

        if declarations and re.search(r"(?:할인율|WACC|성장률|마진).{0,30}%", request.question, re.I):
            canvas["_savedModels"] = _existing_valuations(declarations, request.state or {}, named=True)

        async def finish_connected_canvas(result):
            nonlocal staged
            if not result.completed:
                if agent_runtime and (applied or inline_program):
                    result = deep_research.ResearchResult(
                        result.brief, result.observations, summary_pending=True,
                    )
                elif not (agent_runtime and "cash" in result.observations):
                    raise ValueError("실행을 완료하지 못해 캔버스 변경을 저장하지 않았습니다.")
            if result.summary_pending:
                answer = _validated_edit_summary(document, staged, applied, inline_program)
                if preserved_rejection:
                    answer += "\n\n먼저 검증한 편집만 반영했으며 이후의 별도 편집은 적용하지 않았습니다."
                for patch in preview:
                    writer(patch)
                event = {"type": "answer", "message": answer}
                if inline_program:
                    event["program"] = inline_program
                writer(event)
                return _turn_result(preview, answer, inline_program), staged
            if sec_pilot and not result.observations and os.getenv("SEC_LEXICAL_PILOT_ONLY") != "1":
                writer({"type": "status", "message": "기본 파일럿 근거가 없어 로컬 색인과 SEC 원문을 확인합니다."})
                alternative = await filing_alternative(request.question)
                result = deep_research.ResearchResult(
                    "\n\n".join(part for part in (
                        alternative.get("analysis"), ("기본 원격 파일럿에서 근거를 확보하지 못해 로컬 색인을 사용했습니다." if alternative.get("mode")=="edgar_local_graph" else result.brief), alternative["scopeNote"],
                    ) if part),
                    {"originals": {"tool": "sec_originals", "payload": alternative}},
                )
            answer = (
                staged_template_summary if staged_template in ("business-cycle", "tiger-cub-overview")
                else result.brief or "요청을 완료했습니다."
            )
            if last_rejection and not applied and not inline_program:
                answer = f"캔버스 변경을 적용하지 못했습니다. {last_rejection}"
            elif preserved_rejection:
                answer = "먼저 검증한 편집만 저장했습니다. 이후의 별도 편집은 적용하지 않았습니다. 여러 변경은 한 요청에 묶어 다시 지정해 주세요."
            if (
                sec_pilot and request.contextMode != "answer"
                and not re.search(r"채팅(?:에|으로)(?:만)?|\bin chat\b", request.question, re.IGNORECASE)
            ):
                try:
                    pilot_patch = _sec_pilot_table_patch(staged, result.observations)
                    if pilot_patch:
                        staged = await stage_draft_edits(staged, [{"kind": "create", "patches": [pilot_patch]}], [])
                        preview.append(pilot_patch)
                except ValueError as error:
                    log_failure("sec_pilot_table_rejected", error_type=type(error).__name__)
                    answer += "\n\n공시 표를 작업판에 추가하지 못했습니다. 아래 발췌문은 열 수 있습니다."
            issuer = _company_introduction_ticker(request.question)
            if issuer and not answer_only and not request.program and not request.quote:
                quarter = overview_quarter(issuer.upper(), result.observations)
                if quarter and quarter not in (staged.get("program") or ""):
                    name = "quarter_" + uuid4().hex[:10]
                    title = f"{issuer} · 확인된 최근 분기 연결 실적"
                    parts = statements(staged["program"]) if staged.get("program") else {}
                    patch = {"type": "patch", "blocks": [{"statement": name, "title": title}],
                             "program": append_children(parts, [name]) + f"\n{name} = Card([Title({_literal(title)}),{quarter}])"}
                    try:
                        staged = await stage_draft_edits(staged, [{"kind": "create", "patches": [patch]}], [])
                        preview.append(patch)
                    except ValueError as error:
                        log_failure("overview_quarter_rejected", error_type=type(error).__name__)
                        answer += "\n\n분기 실적 표를 저장하지 못했습니다."
            if not valuation_chat_only and "cash" in result.observations:
                report=result.observations["cash"]["payload"]
                try:
                    snapshot = _cash_patch(staged, report, request.selectedIds or [])
                    kind = "update" if snapshot.get("selectedIds") else "create"
                    staged = await stage_draft_edits(staged, [{"kind": kind, "patches": [snapshot]}], [])
                    preview.append(snapshot)
                except ValueError as error:
                    log_failure("cash_panel_rejected",error_type=type(error).__name__)
                    answer+="\n\n현금흐름 표 저장 실패."
            if not valuation_chat_only:
                try:
                    patch = _valuation_patch(staged, result.observations)
                    if patch:
                        staged = await stage_draft_edits(staged, [{"kind": "create", "patches": [patch]}], [])
                        preview.append(patch)
                except ValueError as error:
                    log_failure("valuation_panel_rejected", error_type=type(error).__name__)
                    answer += "\n\n가치평가 계산기를 작업본에 추가하지 못했습니다."
            answer = _append_sec_pilot_evidence_links(answer, result.observations)
            notes = [note for price in staged_prices.values() for note in indicator_notes(price, answer)]
            if notes:
                answer += "\n\n" + "\n".join(f"- {note}" for note in dict.fromkeys(notes))
            for patch in preview:
                writer(patch)
            event = {"type": "answer", "message": answer}
            if inline_program:
                event["program"] = inline_program
            writer(event)
            return _turn_result(preview, answer, inline_program), staged

        prior_questions = [
            turn["question"] for turn in project_conversation({**state, "canvasDocument": document})
            if turn.get("question") and turn.get("id") != state.get("turnId")
        ]
        if _requires_unavailable_wilshire(request.question, prior_questions):
            answer = (
                "Valley AI 정의에 필요한 Wilshire 5000 구성종목 시가총액 합계(USD)가 "
                "현재 데이터 연결에 없어 값이나 Z-score를 산출할 수 없습니다. "
                "원하시면 Fed Z.1 공개 거래 기업 주식가치/GDP 또는 Yahoo 가격지수 포인트 "
                "프록시를 별도 지표로 표시할 수 있습니다."
            )

            async def finish_unavailable(_result):
                writer({"type": "answer", "message": answer})
                return _turn_result([], answer), document

            if defer:
                return deep_research.ResearchResult(answer, {}), finish_unavailable
            return await finish_unavailable(None)

        args = (
            active_model, request.question, request.ticker, lookup,
            lambda message: writer({"type": "status", "message": message}),
        )
        kwargs = {"canvas": canvas, "stage_canvas_edit": edit_canvas, "writer": writer}
        if canvas_agent is deep_research.research_brief:
            kwargs.update(
                invalidate_sec=invalidate_sec, skill_messages=skill_messages, sec_pilot=sec_pilot,
                stage_canvas_template=stage_canvas_template,
            )
        if agent_runtime:
            runtime_name = "Antigravity ACP" if agent_runtime == "agy-acp" else "Codex CLI"
            writer({"type": "status", "message": f"{runtime_name}로 리서치 캔버스 조사를 시작합니다."})
            if answer_only:
                kwargs.pop("stage_canvas_template", None)
            kwargs["agent_edits"] = True
            prepared = deep_research.prepare_research(*args, **kwargs)
            result = prepared if isinstance(prepared, deep_research.ResearchResult) else await run_agent_research(
                agent_runtime, prepared,
            )
            return await finish_connected_canvas(result)
        if defer:
            if not (sec_pilot or document.get("blocks") or document.get("program") or document.get("conversation")):
                if issuer := basic_issuer(request):
                    kwargs["basic_ticker"] = issuer
            research = deep_research.prepare_research(*args, **kwargs)
            return research, finish_connected_canvas
        result = await canvas_agent(*args, **kwargs)
        return await finish_connected_canvas(result)


    return execute, run_connected_canvas
