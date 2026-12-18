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
    trailing_eps,
)
from domains.research_canvas.oecd_cli import cli_comparison
from domains.research_canvas.sec_alternative import ai_evidence_label, indexed_filings as filing_alternative
from domains.research_canvas.sec_quarters import read_sec_quarters
from domains.research_canvas.valuation import LABELS, ValuationRequest, value_scenario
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
    NARRATIVE_PROMPT,
    SYNTHESIS_PROMPT,
)
from ..schemas import (
    BLOCK_LIMIT_MESSAGE,
    MAX_CANVAS_PROGRAM_LENGTH,
    Block,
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
from ..tools.research.market_indicators import indicator_notes, latest_indicators
from ..tools.research.market_rsi import describe_rsi, rsi_evidence, rsi_observations
from ..tools.research.research_metrics import volume_profile_tool
from ..tools.research.verified_observations import (
    FRED_CHART_SERIES,
    fred_note,
    fred_points,
    fred_unit,
    single_fred_series,
    read_verified_observations,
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
    WORKBOOK_TEMPLATES,
    CanvasTemplateId,
)
from .conversation import project_conversation
from .deep_research import research_brief
from .diagnostics import log_failure
from .draft_document import draft_symbol, normalize_draft_ticker, stage_draft_edits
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
from .openui.panels.checklist_panel import monthly_checklist
from .openui.panels.commodity_programs import commodity_completion, commodity_prices
from .openui.panels.filing_report import (
    filing_report_blocks,
    select_filing_evidence,
    write_filing_brief,
)
from .openui.panels.index_change_panel import index_change_panel
from .openui.panels.kospi_mdd import kospi_ranking_panel
from .openui.panels.market_programs import business_cycle, cycle_coverage
from .openui.panels.monthly_comparison_panel import monthly_comparison_panel
from .openui.panels.observation_panel import observation_catalog, observation_panel
from .openui.panels.price_evidence import price_evidence_view, price_provenance
from .openui.panels.relationship_panel import relationship_panel
from .openui.panels.sec_fiscal_views import (
    fiscal_view,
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
from .openui.panels.switchable_observation import switchable_observation
from .openui.panels.valuation_model import valuation_panel
from .openui.panels.valuation_scenario import (
    combine_scenarios,
    eps_coverage,
    implied_eps_view,
    scenario_title,
    scenario_view,
)
from .openui.panels.volume_panel import volume_panel
from .openui.program import (
    NAME,
    append_children,
    argument_ranges,
    company_overview,
    new_canvas_item_errors,
    reachable_statements,
    render,
    scoped_patch,
    statements,
    tokens,
)
from .openui.program import literal as _literal
from .openui.rendering import (
    _explicit_rsi,
    _fred_plot,
    _indicator_plot,
    _visual_program,
    quarterly_segment_request,
)
from .openui.rich_text import (
    RichTextDocument,
    RichTextEdit,
    editable_bindings,
    editor_bindings,
    rich_text_block,
    rich_text_excerpt,
)
from .plan_views import reconcile_views, sec_metric_view
from .planning import (
    _company_introduction_ticker,
    _market_chart_plan,
    _plan_turn,
    _simple_commodity_request,
)
from .research_response import (
    Record,
    StateValue,
    fresh_observations_requested,
    research_lead,
    source_refresh_summary,
)

logger = logging.getLogger(__name__)







def _template_panels(template_id: CanvasTemplateId, snapshot: dict | None = None):
    starter = STARTER_TEMPLATES.get(template_id)
    if starter:
        panels = [
            ([panel.name], [panel.declarations], [{"statement": panel.name, "title": panel.title}])
            for panel in starter.panels
        ]
        return panels, starter.answer, starter.inline_program
    build_workbook, answer = WORKBOOK_TEMPLATES[template_id]
    if template_id == "business-cycle" and snapshot is not None:
        return [(children, lines, []) for children, lines in business_cycle(snapshot)], (
            cycle_coverage(snapshot) + " " + answer
        ), None
    return [(children, lines, []) for children, lines in build_workbook()], answer, None


def _context_summary(block: Block | CanvasBlock) -> dict:
    value = block.model_dump(exclude={"program", "evidence"}, exclude_none=True)
    if isinstance(block.query, PriceQuery):
        # Include the request conditions without duplicating large raw indicator payloads.
        query = value["query"]
        try:
            instances = json.loads(query.pop("instances"))
            query["indicatorNames"] = (
                [
                    item["name"][:32]
                    for item in instances[:40]
                    if isinstance(item, dict) and isinstance(item.get("name"), str)
                ]
                if isinstance(instances, list)
                else []
            )
        except json.JSONDecodeError:
            query["indicatorNames"] = []
    return value


def _turn_result(
    patches: list[dict], answer: str, inline_chat_program: str | None = None
) -> dict:
    return {
        "result": {
            "patches": patches,
            "answer": answer,
            "inlineChatProgram": inline_chat_program,
        },
        "supportsExtendedCharts": None,
        "blocks": None,
        "program": None,
        "state": None,
        "quote": None,
        "ticker": None,
        "canvas": None,
        "selectedIds": None,
        "contextMode": None,
        "history": None,
        "expectedRevision": None,
        "turnId": None,
    }


def _query_line(
    name: str, query: ResearchCanvasQuery, *, ticker_ref: str, count_ref: str
) -> str:
    if isinstance(query, PriceQuery):
        arguments = (
            f"{{ticker:{ticker_ref},count:{count_ref},interval:{_literal(query.interval)},"
            f"schema_version:2,instances:{_literal(query.instances)}}}"
        )
        return f'{name} = Query("technical_analysis_chart",{arguments},{{bars:[],status:"loading"}})'
    if isinstance(query, SecQuery):
        overview = ",overview:true" if query.overview else ""
        return f'{name} = Query("research_canvas_sec",{{ticker:{ticker_ref}{overview}}},{{rows:[],annualFinancials:[],annualSegments:[],status:"loading"}})'
    return f'{name} = Query("research_canvas_fred",{{series:{_literal(query.series)}}},{{rows:[],status:"loading"}})'


def _state_binding(parts: dict[str, str], state: dict, ref: str):
    if ref in state or ref[1:] in state:
        return state.get(ref, state.get(ref[1:]))
    value = parts.get(ref, "").partition("=")[2].strip()
    if value.startswith("'") and value.endswith("'") and "\\" not in value:
        return value[1:-1]
    try:
        return json.loads(value)
    except ValueError:
        return None


_VISIBLE_QUERY = re.compile(r"""^Query\s*\(\s*(["'])([a-z_]+)\1\s*,\s*\{""")
_CONNECTOR_TYPES = {
    "research_canvas_fred": FredQuery,
    "research_canvas_sec": SecQuery,
    "technical_analysis_chart": PriceQuery,
}


def _query_fields(line: str) -> tuple[str, dict[str, str]] | None:
    source = line.partition("=")[2].strip()
    header = _VISIBLE_QUERY.match(source)
    if not header:
        return None
    fields = {}
    for start, end in argument_ranges(source, header.end()):
        key, colon, value = source[start:end].partition(":")
        key = key.strip().strip("\"'")
        if not colon or not key or not value.strip():
            return None
        fields[key] = value.strip()
    return header[2], fields


def _query_value(value: str, parts: dict[str, str], state: dict):
    if re.fullmatch(rf"\${NAME}", value):
        return _state_binding(parts, state, value)
    if value.startswith("'") and value.endswith("'") and "\\" not in value:
        return value[1:-1]
    return json.loads(value)


def _resolved_query(
    tool: str, fields: dict[str, str], parts: dict[str, str], state: dict,
) -> ResearchCanvasQuery | None:
    model = _CONNECTOR_TYPES.get(tool)
    if model is None:
        return None
    fields = {key: value for key, value in fields.items() if key in model.model_fields and key != "type"}
    scope = state.get("$researchCanvasPeriod")
    if (
        model is PriceQuery and scope in ("3m", "1y")
        and fields.get("ticker") == "$ticker" and fields.get("count") == "$period"
        and fields.get("interval") in ('"1d"', '"1wk"', "'1d'", "'1wk'")
    ):
        count, interval = (63, "1d") if scope == "3m" else (52, "1wk")
        fields.update(count=str(count), interval=json.dumps(interval))
    try:
        args = {key: _query_value(value, parts, state) for key, value in fields.items()}
        if isinstance(args.get("ticker"), str):
            args["ticker"] = args["ticker"].upper()
        return model.model_validate(args)
    except ValueError:
        return None


def _existing_valuations(parts: dict[str, str], state: dict, *, named=False) -> list[dict]:
    """Compare effective assumptions, including edited string values and defaults."""
    existing = []
    for identifier, line in reachable_statements(parts, "root").items():
        parsed = _query_fields(line)
        if not parsed or parsed[0] != "research_canvas_valuation":
            continue
        try:
            args = {}
            for key, value in parsed[1].items():
                current = _query_value(value, parts, state)
                args[key] = current.get("value") if isinstance(current, dict) else current
            model = ValuationRequest.model_validate(args).model_dump(exclude_none=True)
            if named:
                parent = identifier.removesuffix("_valuationData")
                title = re.search(r'Title\(("[^"]+")', parts.get(parent, ""))
                if title:
                    model["title"] = json.loads(title[1])
            existing.append(model)
        except ValueError:
            continue
    return existing


def _validated_edit_summary(before, after, operations, inline):
    if inline:
        return "검증한 인라인 결과를 표시했습니다. 최종 해석은 완료하지 못했습니다."
    operations_by_kind = {
        "create": "추가",
        "update": "수정",
        "move": "이동",
        "delete": "삭제",
    }
    changes = [
        f"{operations_by_kind[kind]} {sum(op['kind'] == kind for op in operations)}건"
        for kind in operations_by_kind
        if any(op["kind"] == kind for op in operations)
    ]
    if not changes:
        raise ValueError("검증된 캔버스 편집을 확인할 수 없습니다.")
    if all(before.get(key) == after.get(key) for key in ("program", "state", "blocks")):
        return "검증한 배치에서 실제 캔버스 변경은 없었습니다. 최종 해석은 완료하지 못했습니다."
    lines = ["검증한 캔버스 변경을 반영했습니다. " + ", ".join(changes) + "."]
    old = (
        _existing_valuations(
            statements(before["program"]), before.get("state") or {}, named=True
        )
        if before.get("program")
        else []
    )
    new = (
        _existing_valuations(
            statements(after["program"]), after.get("state") or {}, named=True
        )
        if after.get("program")
        else []
    )
    affected = [model for model in new if model not in old]
    comparisons, required_values = False, False
    for model in affected[:3]:
        payload = {key: value for key, value in model.items() if key != "title"}
        prior = [
            candidate
            for candidate in old
            if candidate.get("title") == model.get("title")
            and candidate.get("method") == model.get("method")
            and candidate.get("currency") == model.get("currency")
        ]
        if len(prior) == 1:
            fields = []
            for key, value in payload.items():
                if key in LABELS and key in prior[0] and prior[0][key] != value:
                    label = LABELS[key].removesuffix(" (%)").removesuffix(" (년)")
                    unit = (
                        "%"
                        if key.endswith("_pct")
                        else (
                            model["currency"]
                            if key in ("net_debt", "fcff", "revenue")
                            else (
                                f"{model['currency']}/주"
                                if key == "price"
                                else "년"
                                if key == "years"
                                else "주"
                                if key == "shares"
                                else ""
                            )
                        )
                    )
                    suffix = ("" if unit == "%" else " ") + unit if unit else ""
                    fields.append(
                        f"{label} {prior[0][key]:,.6g} → {value:,.6g}{suffix}"
                    )
            if fields:
                lines.append("변경한 계산 입력 · " + " / ".join(fields) + ".")
        outcome = value_scenario(ValuationRequest.model_validate(payload))
        label = model.get("title") or outcome.get("methodology", "").split(".")[0]
        lines.append(f"{label} · {outcome['summary']}")
        if outcome["status"] != "ready":
            continue
        if comparison := outcome.get("comparison"):
            lines.append(comparison)
            comparisons = True
        for name, value, unit in outcome["table"]:
            if name.startswith("입력 비교 가격을 설명할"):
                numerical = re.fullmatch(r"-?[\d,.]+", value)
                suffix = ("" if unit == "%" else " ") + unit if numerical else ""
                lines.append(f"{name} · {value}{suffix}.")
                required_values = True
                break
    if not affected:
        lines.append(
            "검증된 계산 입력 변경을 확인할 수 없어 새 적정가나 비교 판단은 제시하지 않습니다."
        )
    elif not comparisons or not required_values:
        missing = []
        if not comparisons:
            missing.append("기준가 대비 판단")
        if not required_values:
            missing.append("필요 현금흐름 또는 목표 마진 역산")
        lines.append(
            "저장한 계산 입력에서 " + "·".join(missing) + "을 확인하지 못했습니다."
        )
    if len(affected) > 3:
        lines.append(
            f"그 밖의 변경 모형 {len(affected) - 3}건은 저장된 계산기에서 확인할 수 있습니다."
        )
    lines.append("최종 해석은 완료하지 못했습니다.")
    return "\n\n".join(lines)


def _cash_patch(document, report, selected=()):
    from .openui.owner_revision import owner_revision

    parts = statements(document["program"]) if document.get("program") else {}
    name = "cash" + uuid4().hex[:10]
    title = report.get("title", "현금흐름 검증 · 초기 가정과 비교")
    rows = []
    for row in report["rows"]:
        links = [
            f'Link("공시 {i + 1}",{_literal(url)})' for i, url in enumerate(row[-1])
        ]
        cell = (
            "Col([" + ",".join(links) + "])"
            if links
            else _literal("출처 미확인" if report.get("title") and not report.get("local") else "사용자 입력·계산")
        )
        rows.append("[" + ",".join([*map(_literal, row[:-1]), cell]) + "]")
    items = [
        f"Title({_literal(title)})",
        f"Text({_literal(report['notes'][0])})",
        f"Table({_literal(report['headers'])},[{','.join(rows)}])",
    ]
    for note in report["notes"][1:]:
        links = re.findall(r"\[([^\]]+)\]\((https://(?:www|data)\.sec\.gov/[^)]+)\)", note)
        for label, url in links:
            note = note.replace(f"[{label}]({url})", label)
        items.append(f"Text({_literal(note)})")
        items.extend(f"Link({_literal(label)},{_literal(url)})" for label, url in links)
    items.extend(
        f"Link({_literal(label)},{_literal(url)})" for label, url in report["sources"]
    )
    card = f"Card([{','.join(items)}])"
    if patch := owner_revision(document, parts, report, card, items[2], selected):
        return patch
    program = append_children(parts, [name]) + f"\n{name} = {card}"
    return {
        "type": "patch",
        "program": program,
        "blocks": [{"statement": name, "title": title}],
    }


def _valuation_patch(document: dict, observations: dict) -> dict | None:
    """Supply missing interactive models even when the agent only returned prose."""
    models = [
        item["payload"] for item in observations.values()
        if item.get("tool") == "calculate_valuation" and item["payload"].get("status") == "ready"
    ]
    rejected = observations.get("rejected_ddm", {}).get("payload")
    if rejected and not any(m["inputs"]["method"] == "ddm" for m in models):
        models.append(rejected)
    if not models:
        return None
    parts = statements(document["program"]) if document.get("program") else {}
    existing = _existing_valuations(parts, document.get("state") or {})
    names, lines, blocks = [], [], []
    for payload in models:
        if payload["inputs"] in existing:
            continue
        existing.append(payload["inputs"])
        name = f"valuation_{uuid4().hex[:10]}"
        names.append(name)
        lines.extend(valuation_panel(name, payload))
        title = payload["title"]
        lines.append(f"{name} = Card([Title({_literal(title)}),{name}_model])")
        blocks.append({"statement": name, "title": title})
    if not names:
        return None
    return {"type": "patch", "program": "\n".join([append_children(parts, names), *lines]), "blocks": blocks}


def _existing_queries(parts: dict[str, str], state: dict) -> dict[str, ResearchCanvasQuery]:
    """Resolve reusable connector calls with literal arguments or current state bindings."""
    collected = {}
    for name, line in reachable_statements(parts, "root").items():
        parsed = _query_fields(line)
        if parsed and (query := _resolved_query(*parsed, parts, state)) is not None:
            collected[name] = query
    return collected


def _price_bindings(
    parts: dict[str, str], state: dict
) -> dict[tuple, tuple[str, str, str]]:
    bindings = {}
    for name, line in parts.items():
        parsed = _query_fields(line)
        if not parsed or parsed[0] != "technical_analysis_chart":
            continue
        tool, fields = parsed
        ticker_ref, count_ref = fields.get("ticker", ""), fields.get("count", "")
        if (
            not re.fullmatch(rf"\${NAME}", ticker_ref)
            or not re.fullmatch(rf"\${NAME}", count_ref)
            or fields.get("schema_version") != "2"
        ):
            continue
        query = _resolved_query(tool, fields, parts, state)
        if isinstance(query, PriceQuery) and query.instances == "[]":
            bindings.setdefault((query.ticker, query.interval, query.count), (name, ticker_ref, count_ref))

    return bindings


def _visible_query(
    query: ResearchCanvasQuery, parts: dict[str, str], state: dict,
    evaluated: ResearchCanvasQuery | None = None,
) -> ResearchCanvasQuery | None:
    matching = []
    for line in parts.values():
        parsed = _query_fields(line)
        if parsed and _CONNECTOR_TYPES.get(parsed[0]) is type(query):
            matching.append(_resolved_query(*parsed, parts, state))
    if not matching:
        return query
    for candidate in (evaluated, query):
        if candidate is not None and candidate in matching:
            return candidate
    # The renderer evaluates expressions outside the server's scalar resolver.
    # A current evaluated query is scoped to the same saved declaration by the caller.
    if evaluated is not None and type(evaluated) is type(query) and None in matching:
        return evaluated
    return matching[0] if len(matching) == 1 else None


def _draft_bindings(document: dict, ticker: str | None) -> dict:
    """Project saved renderer bindings onto the bounded planner state."""
    bindings = {"$ticker": ticker} if ticker else {}
    record_bytes = 0
    adapter = TypeAdapter(StateValue)
    row_adapter = TypeAdapter(Record)
    for key, value in (document.get("state") or {}).items():
        if not key.startswith("$") or key in bindings:
            continue
        if isinstance(value, dict) and "value" in value:
            value = value["value"]
        if isinstance(value, list):
            if not re.search(r"(^\$|_)(history|assumptions)$", key):
                continue
            recent = []
            for row in reversed(value[-100:]):
                try:
                    valid_row = row_adapter.validate_python(row, strict=True)
                except ValidationError:
                    continue
                size = len(json.dumps(valid_row, ensure_ascii=False, separators=(",", ":")).encode())
                if record_bytes + size > 12000:
                    break
                record_bytes += size
                recent.append(valid_row)
            value = list(reversed(recent))
        try:
            bindings[key] = adapter.validate_python(value, strict=True)
        except ValidationError:
            continue
        if len(bindings) == 100:
            break
    return bindings


def _draft_request(state: ResearchCanvasState, document: dict) -> Request:
    document = normalize_draft_ticker(document)
    blocks = document["blocks"]
    saved_program = document.get("program")
    program = saved_program if blocks else None
    parts = statements(saved_program) if saved_program else {}
    saved_state = document.get("state") or {}
    ticker = saved_state.get("$ticker") or draft_symbol(_state_binding(parts, {}, "$ticker"))
    bindings = _draft_bindings(document, ticker)
    rendered = {
        block["id"]: block
        for block in state.get("canvas") or []
        if isinstance(block, dict) and isinstance(block.get("id"), str)
    }
    rich_text_state = {}
    for binding in {binding for line in parts.values() for binding in editor_bindings(line)}:
        saved_value = saved_state.get(binding)
        if isinstance(saved_value, dict) and "value" in saved_value:
            saved_value = saved_value["value"]
        try:
            rich_text_state[binding] = RichTextDocument.model_validate(saved_value)
        except ValidationError:
            continue
        if len(rich_text_state) == 100:
            break
    canvas = []
    for block in blocks:
        block_id, declaration = block["id"], block.get("declaration")
        legacy_prefix = "saved_" + "_".join(f"{ord(char):x}" for char in block_id) + "_"
        legacy = not program or bool(declaration and declaration.startswith(legacy_prefix))
        rendered_declaration = declaration or (f"{legacy_prefix}root" if not program else None)
        saved = CanvasBlock.model_validate({
            "id": block_id,
            "title": block["title"][:160],
            "statement": declaration,
            "parentId": block.get("parentId"),
            "program": block.get("program"),
            "query": block.get("query"),
            **{key: block[key][:limit] for key, limit in (
                ("source", 160), ("sourceUrl", 500), ("asOf", 40), ("analysisAt", 40),
            ) if key in block},
            **block["layout"],
        })
        try:
            context = CanvasBlock.model_validate(rendered[block_id])
        except (KeyError, ValidationError):
            context = None
        if context and (context.statement not in (saved.statement, rendered_declaration) or context.parentId != saved.parentId):
            context = None
        original_query = saved.query
        evaluated = context.query if context and context.queryIsCurrent else None
        candidate = original_query or evaluated
        if candidate:
            if legacy and evaluated is not None and type(evaluated) is type(candidate):
                # Legacy connectors merge evaluated DSL arguments over saved metadata.
                candidate = evaluated
            elif legacy and ticker and block.get("linked") is not False and isinstance(candidate, (PriceQuery, SecQuery)):
                candidate = candidate.model_copy(update={"ticker": ticker})
            saved.query = _visible_query(
                candidate, reachable_statements(parts, declaration), bindings, evaluated,
            )
            saved.queryIsCurrent = saved.query is not None
        if context and (original_query is None or context.query == saved.query):
            saved.evidence = [
                item for item in context.evidence
                if item.tool != "technical_analysis_chart" or (
                    isinstance(saved.query, PriceQuery)
                    and saved.query == context.query
                    and isinstance(item.data.get("symbol"), str)
                    and item.data["symbol"].upper() == saved.query.ticker.upper()
                    and item.data.get("interval") == saved.query.interval
                    and type(item.data.get("barCount")) is int
                    and 0 < item.data["barCount"] <= saved.query.count
                )
            ]
        canvas.append(saved)
    completed = [
        turn for turn in project_conversation({**state, "canvasDocument": document})
        if turn.get("status") in (None, "complete")
    ]
    history = [
        {"role": role, "text": message[:4000]}
        for turn in completed[-4:]
        for role, message in (("user", turn["question"]), ("assistant", turn.get("answer")))
        if message
    ]
    return Request.model_validate({
        **state,
        "workbook": None,
        "ticker": ticker,
        "program": program,
        "state": bindings,
        "richTextState": rich_text_state,
        "blocks": None,
        "canvas": canvas,
        "history": history,
    })


def _ticker_binding(
    parts: dict[str, str], state: dict, ticker: str, namespace: str, lines: list[str]
) -> str:
    for ref in parts:
        if ref == "$ticker" or (ref.startswith("$") and ref.endswith("_ticker")):
            value = _state_binding(parts, state, ref)
            if isinstance(value, str) and value.upper() == ticker.upper():
                return ref
    saved_ticker = draft_symbol(state.get("$ticker"))
    common_reserved = "$ticker" in parts or (saved_ticker and saved_ticker.upper() != ticker.upper())
    ref = f"${namespace}_ticker" if common_reserved else "$ticker"
    lines.append(f"{ref} = {_literal(ticker)}")
    return ref


def _valuation_summary(matched: dict | None, *, stamp: str) -> str:
    if matched is None:
        return "같은 종목의 USD 종가와 해당 시점까지 공시된 연속 4개 분기의 희석 EPS를 확인할 수 없습니다."
    return (
        f"### {matched['ticker']} 추정 PER: {matched['ratio']:.2f}×\n"
        f"- 종가: {matched['price']:.2f} USD (Yahoo Finance, {matched['priceDate']})\n"
        f"- 최근 4개 분기 희석 EPS의 합계: {matched['eps']:.2f} USD/주 "
        f"(SEC EDGAR, {matched['fromDate']} ~ {matched['toDate']})\n"
        f"- 계산 시점: {stamp}. 연결된 조회 패널의 새 결과와 별도로 보존됩니다."
    )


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


def _indicator_evidence(snapshot: dict) -> list[dict]:
    return [
        {
            "name": item["name"],
            "signal": item["signal"],
            "status": item["status"],
            "series": [
                {
                    "unit": item_series["unit"],
                    "label": item_series["label"],
                    "values": item_series["values"][-12:],
                }
                for item_series in item["series"]
            ],
        }
        for item in snapshot.get("indicators", [])
    ]


def _bounded_evidence(snapshot: dict) -> dict:
    if "bars" not in snapshot:
        return {
            **snapshot,
            "rows": snapshot.get("rows", [])[-40:],
            "annualFinancials": snapshot.get("annualFinancials", [])[-3:],
            "annualSegments": snapshot.get("annualSegments", [])[-24:],
            "quarterlySegments": snapshot.get("quarterlySegments", [])[-32:],
        }
    bars = snapshot["bars"]
    return {
        "source": snapshot["source"],
        "asOf": snapshot["as_of"],
        "autoAdjust": snapshot.get("auto_adjust"),
        "currency": snapshot["currency"],
        "symbol": snapshot["symbol"],
        "firstBar": bars[0] if bars else None,
        "recentBars": bars[-12:],
        "indicators": _indicator_evidence(snapshot),
        "warnings": snapshot["warnings"],
    }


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


async def _read_verified_fred(
    reader: Callable[[ResearchCanvasQuery], Awaitable[dict]], query: FredQuery,
) -> dict:
    try:
        return await reader(query)
    except ResearchCanvasDataError as error:
        if error.status not in {429, 502, 503, 504}:
            raise
    return await reader(query)


def _source_metadata(snapshot: dict) -> dict:
    return {
        key: value
        for key, value in {
            "source": snapshot.get("source"),
            "sourceUrl": snapshot.get("sourceUrl") or snapshot.get("source_url"),
            "asOf": snapshot.get("asOf") or snapshot.get("as_of"),
        }.items()
        if value is not None
    }


def _panel_completion(
    title: str,
    panel: PanelPlan,
    program: str,
    query: ResearchCanvasQuery | None,
    snapshot: dict,
    *,
    verified_fred: bool = False,
) -> str:
    display = tokens(program)
    has_table = bool(re.search(r"\b(?:Table|ResearchCanvasData)\s*\(", display))
    has_chart = bool(
        re.search(r"\b(?:Chart|FinancialChart(?:Plot)?|FinancialSeriesChart|ResearchCanvasRsi)\s*\(", display)
    )
    if panel.type == "fred":
        has_table = panel.fred_display != "chart"
    if has_table and has_chart:
        layout = "차트와 표를"
    elif has_table:
        layout = "표를"
    elif has_chart:
        layout = "차트를"
    else:
        layout = "패널을"
    message = f"‘{title}’ {layout} 추가했어요."
    if query is None:
        return message
    if snapshot.get("error") or snapshot.get("status") == "unavailable":
        if verified_fred and isinstance(query, FredQuery):
            return message + " 답변 생성 시점에는 자료를 불러오지 못했어요. 해당 패널에서 다시 조회할 수 있어요."
        return message + " 현재 자료를 불러오지 못했어요. 해당 패널에서 다시 조회할 수 있어요."
    if isinstance(query, PriceQuery) and snapshot.get("bars"):
        unit = "주봉" if query.interval == "1wk" else "일봉"
        if period := _explicit_rsi(query):
            return message + " " + describe_rsi(rsi_evidence(snapshot, period))
        notes = indicator_notes({
            "ticker": query.ticker, "currency": snapshot.get("currency"), "indicators": latest_indicators(snapshot),
        })
        return " ".join([message, f"{query.ticker}의 {unit} {len(snapshot['bars'])}개를 기준으로 구성했어요.", *notes])
    if isinstance(query, SecQuery) and (
        snapshot.get("rows") or snapshot.get("annualFinancials")
    ):
        return message + f" {query.ticker}의 SEC 공시에서 회계 기간별 수치를 확인할 수 있어요."
    if isinstance(query, FredQuery) and snapshot.get("rows"):
        return message + f" FRED에서 조회한 {query.series} 관측값을 확인할 수 있어요."
    return message + " 표시할 자료가 아직 없어요."


def _synthesis_evidence(snapshot: dict) -> dict:
    if "error" in snapshot:
        return {"error": snapshot["error"]}
    metadata = _source_metadata(snapshot)
    if "bars" in snapshot:
        bars = snapshot["bars"]
        return {
            **metadata,
            "autoAdjust": snapshot.get("auto_adjust"),
            "currency": snapshot.get("currency"),
            "observationCount": len(bars),
            "firstBar": bars[0] if bars else None,
            "recentBars": bars[-12:],
            "indicators": _indicator_evidence(snapshot),
            "warnings": snapshot.get("warnings", []),
        }
    rows = snapshot.get("rows", [])
    return {
        **metadata,
        "unit": snapshot.get("unit"),
        "frequency": snapshot.get("frequency"),
        "status": snapshot.get("status"),
        "observationCount": len(rows),
        "firstObservation": rows[0] if snapshot.get("series") and rows else None,
        "recentRows": rows[-8:] if snapshot.get("series") else rows[:12],
        "annualFinancials": snapshot.get("annualFinancials", [])[-3:],
    }


def _synthesis_observation(observation: dict, dataset: str) -> dict:
    payload = observation.get("payload", {})
    rows = payload.get(dataset) or []

    def sample(row: dict) -> dict:
        return {
            key: value[:240] if isinstance(value, str) else value
            for key, value in list(row.items())[:16]
            if value is None or isinstance(value, (str, int, float, bool))
        }

    sources = [
        {key: item[key][:360] for key in ("id", "url") if isinstance(item.get(key), str)}
        for item in (payload.get("sources") or [])[:16] if isinstance(item, dict)
    ]
    report_context = {}
    if observation.get("tool") == "read_market_closes":
        report_context = {
            key: payload[key] for key in ("ticker", "interval", "autoAdjust", "rsi") if key in payload
        }
    if observation.get("tool") == "kospi_drawdowns" and dataset == "rows":
        top_fields = ("period", "peakDate", "peakHigh", "troughDate", "troughLow", "drawdownPct")
        missing_dates = payload.get("missingDates", [])
        report_context = {
            "top": [{key: row[key] for key in top_fields if key in row} for row in payload.get("top", [])[:10]],
            "rankingBasis": payload.get("rankingBasis"),
            "firstDate": payload.get("firstDate"),
            "dailyObservationCount": payload.get("observations"),
            "missingDateCount": len(missing_dates),
            "missingDates": missing_dates[:10],
            "unavailableYears": payload.get("unavailableYears", []),
            "insufficientYears": payload.get("insufficientYears", []),
        }
    if observation.get("tool") == "read_filing_report":
        filing = payload.get("filing") or {}
        excerpts = [entry for entry in (payload.get("excerpts") or []) if isinstance(entry.get("text"), str)]
        # Give each verified Item or topic one slot before taking more from the same section.
        representatives = {}
        for entry in excerpts:
            representatives.setdefault(entry.get("itemCode") or entry.get("topic"), entry)
        sample_excerpts = list(representatives.values())
        sample_excerpts.extend(entry for entry in excerpts if entry not in sample_excerpts)
        report_context = {
            "filing": {
                key: filing.get(key)
                for key in ("issuer", "form", "reportDate", "filingDate", "sourceUrl")
            },
            "excerpts": [
                {**excerpt, "text": excerpt["text"][:660]}
                for excerpt in sample_excerpts[:8]
            ],
            "limitations": payload.get("limitations", []),
        }
    return {
        **_source_metadata(payload),
        **report_context,
        "asOf": payload.get("asOf") or payload.get("periodEnd"),
        "tool": observation.get("tool"),
        "dataset": dataset,
        "status": payload.get("status"),
        "unit": payload.get("unit"),
        "frequency": payload.get("frequency"),
        "fieldUnits": dict(list((payload.get("fieldUnits") or {}).items())[:16]),
        "sources": sources,
        "scopeNote": (payload.get("scopeNote") or "")[:800],
        "observationCount": len(rows),
        **{key: payload[key] for key in ("requestedCount", "missingCount") if key in payload},
        "firstRow": sample(rows[0]) if rows else None,
        "lastRows": [sample(row) for row in rows[-8:]],
    }


def _verified_ttm_symbols(observations: dict) -> set[str]:
    close_dates = {
        (item["payload"]["ticker"], item["payload"]["asOf"])
        for item in observations.values()
        if item["tool"] == "read_market_closes"
        and item["payload"].get("ticker") and item["payload"].get("asOf")
        and item["payload"].get("autoAdjust") is False
    }
    return {
        item["payload"]["ticker"]
        for item in observations.values()
        if item["tool"] == "read_sec_quarters"
        and item["payload"].get("metric") == "dilutedEps"
        and (item["payload"].get("ticker"), item["payload"].get("through")) in close_dates
    }


def _sec_graph_render_context(observations: dict) -> dict:
    """Carry the selected filing evidence into the separate model call that writes the panel."""
    by_observation = {}
    keys = ("filingId", "ticker", "reportDate", "formType", "sourceUrl", "itemCode", "type", "citationStatus",
            "conceptQName", "normalizedValue", "unit", "instantDate", "startDate", "endDate",
            "dimensions", "isNil", "conflict", "selectionReason", "evidenceUrl", "filingDate", "form")
    for key, observation in observations.items():
        payload = observation["payload"]
        if payload.get("evidenceKind") != "sec_filing_graph":
            continue
        text_limit = 4500 if observation["tool"] == "get_sec_filing_content" else 2100
        rows = []
        for row in payload.get("rows", []):
            sample = {field: row[field] for field in keys if row.get(field) is not None}
            for field in ("text", "excerpt", "quote"):
                if isinstance(row.get(field), str):
                    sample[field] = row[field][:text_limit]
            if observation["tool"] == "search_sec_lexical_pilot":
                sample["paths"] = row.get("paths", [])
            if chunks := row.get("supportingChunks"):
                sample["supportingExcerpts"] = [chunk["text"][:2500] for chunk in chunks if chunk.get("text")]
            rows.append(sample)
        by_observation[key] = {"tool": observation["tool"], "rows": rows, "sources": payload.get("sources", [])}
    return {"secFilingEvidence": by_observation} if by_observation else {}



def _append_sec_pilot_evidence_links(answer: str, observations: dict) -> str:
    links = {}
    for observation in observations.values():
        if observation["tool"] not in {"search_sec_lexical_pilot", "sec_originals"}:
            continue
        for row in observation["payload"]["rows"]:
            evidence_url = row["evidenceUrl"]
            section = row.get("topic") or f"Item {row['itemCode']}"
            source_form = f"{row['form']} / {row['exhibit']}" if row.get("exhibit") else row["form"]
            label = f"{row['ticker']} · {source_form} · {row['filingDate']} · {section}"
            key = evidence_url if observation["tool"] == "sec_originals" else row["filingId"]
            links.setdefault(key, (evidence_url, label))
    missing = [f"- [{label}]({url})" for url, label in links.values() if f"]({url})" not in answer]
    if not missing:
        return answer
    return answer + "\n\n**공시 조회 근거**\n" + "\n".join(missing[:8])



def _sec_pilot_table_patch(document: dict, observations: dict) -> dict | None:
    rows = {}
    scope_note = ""
    local_index = False
    for observation in observations.values():
        if observation["tool"] in {"search_sec_lexical_pilot", "sec_originals"}:
            if observation["payload"].get("mode") in ("edgar_request_graph","edgar_local_graph"):
                local_index = observation["payload"]["mode"]=="edgar_local_graph"
                scope_note = observation["payload"].get("scopeNote", "")
            for row in observation["payload"]["rows"]:
                rows.setdefault((row["evidenceUrl"], row.get("topic")), row)
    if not rows:
        return None
    current = document.get("program")
    parts = statements(current) if current else {}
    stem = "secPilotEvidence"
    name = next(f"{stem}{ordinal}" for ordinal in range(1, len(parts) + 2) if f"{stem}{ordinal}" not in parts)
    table = []
    alternative = all("topic" in row for row in rows.values())
    for row in list(rows.values())[:10]:
        if alternative:
            relation = row.get("evidenceClass") or "언급 · 거래 미확인"
            if row.get("party"):
                relation += f" · {row['party']}"
            if row.get("sharedMention"):
                relation += " · 여러 발행사에서 같은 제품·기술 언급"
            if ai_scope := ai_evidence_label(row):
                relation += f" · {ai_scope}"
            source_form = f"{row['form']} / {row['exhibit']}" if row.get("exhibit") else row["form"]
            cells = [
                row["ticker"], row["topic"], f"{source_form} · {row['filingDate']} 제출",
                row.get("reportDate") or "미확인", relation, row["excerpt"],
            ]
            link = f'Link("SEC 원문",{_literal(row["sourceUrl"])})'
            table.append("[" + ",".join([*map(_literal, cells), link]) + "]")
            continue
        directions = "; ".join(
            f"{path['source']} → {path['target']} ({path['relation']}): {path['quote']}"
            if path["direction"] == "directed" else f"공통 개체 언급: {path['entity']}"
            for path in row.get("paths", [])
        )
        cells = [row["ticker"], f"{row['form']} · {row['filingDate']} · Item {row['itemCode']}",
                 row["excerpt"], directions or "—"]
        links = (("공시 발췌문", row["evidenceUrl"]), ("SEC 원문", row["sourceUrl"]))
        table.append("[" + ",".join([
            *map(_literal, cells),
            *(f"Link({_literal(label)},{_literal(url)})" for label, url in links),
        ]) + "]")
    headers = _literal(["기업", "공시", "공시 발췌", "관계 근거", "발췌문", "SEC 원문"])
    title = "SEC 공시 조회 근거"
    if alternative:
        headers = _literal(["기업", "언급 주제", "공시", "보고기간 말·사건일", "근거 범위", "원문 발췌", "출처"])
        title = ("로컬 저장형" if local_index else "요청별") + " EDGAR 어휘 그래프 · 원문 근거"
    caption = f"Caption({_literal(scope_note)})," if scope_note else ""
    program = append_children(parts, [name]) + (
        f"\n{name} = Card([Title({_literal(title)},{_literal('md')}),{caption}Table({headers},[{','.join(table)}])])"
    )
    return {"type": "patch", "program": program, "blocks": [{"statement": name, "title": title}]}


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

        async def prepare_views():
            # Independent editorial panels can be composed concurrently. Apply their
            # validated patches in plan order, with reactive queries handled serially.
            start = 0
            while start < len(plan.panels):
                panel = plan.panels[start]
                if panel.type != "visual" or panel.data_source or panel.query_ref:
                    yield f"panel_{uuid4().hex[:10]}", panel, None
                    start += 1
                    continue
                pending = []
                async with asyncio.TaskGroup() as group:
                    for panel in plan.panels[start:start + 3]:
                        if panel.type != "visual" or panel.data_source or panel.query_ref:
                            break
                        name = f"panel_{uuid4().hex[:10]}"
                        status(f"{panel.title} 구성 중")
                        task = group.create_task(_visual_program(
                            name, panel, request.question, None, "", [],
                            {"researchBrief": brief, **graph_context,
                             **({"references": reference_context} if reference_context else {})},
                            model=active_model, check=check,
                        ))
                        pending.append((name, panel, task))
                for name, panel, task in pending:
                    yield name, panel, task.result()
                start += len(pending)

        async def generate_panels(parts: dict[str, str], *, emit: bool) -> list[dict]:
            evidence = []
            state = (request.state or {}) if emit else {}
            bindings = _price_bindings(parts, state)
            live_ticker = _state_binding(parts, state, "$ticker")
            default_ticker = request.ticker or (
                live_ticker if isinstance(live_ticker, str) else None
            )
            async for name, panel, visual_lines in prepare_views():
                if agent_edit is None and panel.type == "valuation" and panel.valuation_basis == "trailing":
                    symbol = panel.ticker or default_ticker
                    if (symbol and symbol.upper() in verified_ttm_symbols) or (
                        not symbol and len(verified_ttm_symbols) == 1
                    ):
                        # Use the point-in-time observations already selected for this edit.
                        panel = panel.model_copy(update={"type": "prose"})
                panel_title = scenario_title(panel) if panel.type == "earnings_scenario" else panel.title
                status(f"{panel_title} 준비 중")
                reused = panel.query_ref
                if reused and (reused not in existing_queries or not emit or panel.type != "visual"):
                    raise CanvasProgramValidationError("invalid_query_reference")
                query = existing_queries[reused] if reused else panel.query(default_ticker)
                sec_fiscal = requested_fiscal_view(request.question, panel.fiscal_view) if isinstance(query, SecQuery) and not reused else None
                price_detail = panel.price_detail if isinstance(query, PriceQuery) and not reused else None
                if price_detail and panel.price_months is not None and query.interval == "1d":
                    query = query.model_copy(update={"count": max(query.count, panel.price_months * 23 + 1)})
                rsi_period = _explicit_rsi(query) if panel.type == "price" and not price_detail else None
                observed_query = (
                    query.model_copy(update={"instances": "[]"})
                    if rsi_period is not None and isinstance(query, PriceQuery)
                    else query
                )
                snapshot = await read(observed_query) if observed_query else {}
                displayed_rsi = rsi_evidence(snapshot, rsi_period) if rsi_period and snapshot.get("bars") else None
                if observed_query and plan.synthesize_evidence:
                    evidence.append(
                        {
                            "title": panel.title,
                            "query": observed_query.model_dump(
                                exclude={"instances"}, exclude_none=True
                            ),
                            "observationSample": {
                                **_synthesis_evidence(snapshot),
                                **({"rsi": displayed_rsi} if displayed_rsi else {}),
                            },
                        }
                    )
                points = None
                if panel.type == "fred" and isinstance(query, FredQuery):
                    if verified_request in {"inflation_expectations", "wti", "vix", "fred_single"}:
                        points = fred_points(query.series, snapshot)
                    catalog_entry = FRED_CATALOG.get(query.series)
                    if verified_request in {"policy_rate", "global_liquidity", "inflation_expectations"}:
                        panel_title = f"{panel.title} ({query.series})"
                    elif query.series == "PCOPPUSDM":
                        panel_title = "월별 구리 가격 · USD/톤 (PCOPPUSDM)"
                    elif catalog_entry:
                        subject = catalog_entry.split("; ", 1)[0]
                        panel_title = f"{subject} ({query.series})"
                metadata = {
                    "statement": name,
                    "title": panel_title,
                    **_source_metadata(snapshot),
                }
                if "error" in snapshot and not (sec_fiscal or price_detail):
                    status(
                        f"{panel.title}의 데이터는 조회 패널에서 다시 시도할 수 있습니다."
                    )
                lines = []
                display = f"{name}_display"
                settings = f"{name}_settings"
                query_panel = f"{name}_query"
                ticker = (
                    getattr(query, "ticker", None)
                    or panel.ticker
                    or default_ticker
                    or ""
                )
                ticker_ref = _literal(ticker)
                count_ref = (
                    _literal(str(query.count)) if isinstance(query, PriceQuery) else ""
                )
                data_name = reused or f"{name}_data"
                if not reused and isinstance(query, PriceQuery) and not price_detail and (
                    query.instances == "[]" or rsi_period is not None
                ):
                    key = (query.ticker, query.interval, query.count)
                    if key in bindings:
                        data_name, ticker_ref, count_ref = bindings[key]
                    else:
                        ticker_ref = _ticker_binding(
                            parts, state, query.ticker, name, lines
                        )
                        count_ref = (
                            f"${name}_period" if "$period" in parts else "$period"
                        )
                        data_name = f"{name}_price" if "price" in parts else "price"
                        bindings[key] = data_name, ticker_ref, count_ref
                        base_query = query.model_copy(update={"instances": "[]"})
                        lines.extend(
                            [
                                f"{count_ref} = {_literal(str(query.count))}",
                                _query_line(
                                    data_name,
                                    base_query,
                                    ticker_ref=ticker_ref,
                                    count_ref=count_ref,
                                ),
                            ]
                        )
                elif not reused and query and not (sec_fiscal or price_detail or points):
                    if isinstance(query, PriceQuery):
                        binding = bindings.get(
                            (query.ticker, query.interval, query.count)
                        )
                        if binding:
                            _, ticker_ref, count_ref = binding
                    if isinstance(query, PriceQuery):
                        ticker_ref = _ticker_binding(
                            parts, state, query.ticker, name, lines
                        )
                    elif isinstance(query, SecQuery):
                        # An issuer-bound filing must not follow the price panel's $ticker control.
                        ticker_ref = "$issuer" if _state_binding(parts, state, "$issuer") == query.ticker else _literal(query.ticker)
                    lines.append(
                        _query_line(
                            data_name, query, ticker_ref=ticker_ref, count_ref=count_ref
                        )
                    )

                title = f"Title({_literal(panel_title)})"
                if panel.type == "checklist":
                    criteria = list(dict.fromkeys(panel.criteria)) or ["종합 판단"]
                    lines.extend(monthly_checklist(name, criteria, data_name if query else None,
                                                   normalized_cli=panel.series == "USALOLITOAASTSAM"))
                    content = f"{name}_checklist"
                elif panel.type == "comparison":
                    comparison_lines = switchable_observation(name, observations, panel)
                    if agent_edit is not None and comparison_lines == [
                        f'{name}_comparison = Text("함께 비교할 관측값을 확인할 수 없습니다.")'
                    ]:
                        raise ValueError(
                            "comparison 패널은 동일한 표/시계열 구조의 관측값만 지원합니다. "
                            "SEC 공시·그래프 비교표는 type='visual'에 openui(Table/Link)를 작성하거나 type='prose'로 만들어 주세요."
                        )
                    lines.extend(comparison_lines)
                    content = f"{name}_comparison"
                    metadata["analysisAt"] = datetime.now(UTC).isoformat()
                    if plan.synthesize_evidence:
                        evidence.append({
                            "title": panel.title,
                            "observationVariants": [
                                _synthesis_observation(observations[observation_id], panel.dataset)
                                for observation_id in dict.fromkeys(panel.observation_ids)
                                if observation_id in observations
                            ],
                        })
                elif panel.type == "volume_profile":
                    observed = observations.get(panel.observation_id, {})
                    if observed.get("tool") != "calculate_volume_profile" and ticker:
                        result = await volume_profile_tool(read).ainvoke({"ticker": ticker, "interval": panel.interval, "count": panel.count})
                        if result.get("status") == "ready":
                            observed = {"tool": "calculate_volume_profile", "payload": result}
                    if observed.get("tool") == "calculate_volume_profile":
                        symbol = observed["payload"]["ticker"]
                        binding = _ticker_binding(parts, state, symbol, name, lines)
                        lines.extend(volume_panel(name, observed, binding, panel.include_eps))
                        content = f"{name}_content"
                    else:
                        content = 'Text("가격대별 거래량 산출 근거를 확보하지 못했습니다.")'
                elif panel.type == "observation":
                    observed = observations.get(panel.observation_id, {})
                    payload = observed.get("payload", {})
                    if plan.synthesize_evidence and observed:
                        evidence.append({
                            "title": panel.title,
                            "observationSample": _synthesis_observation(observed, panel.dataset),
                        })
                    selected_graph_rows = _sec_graph_render_context({
                        key: observations[key] for key in (panel.observation_ids or [panel.observation_id])
                        if key in observations
                    }) if panel.plot == "table" and graph_context else {}
                    ranking = kospi_ranking_panel(name, observed, panel) if observed else None
                    if verified_request == "drawdowns":
                        from .openui.panels.kospi_mdd import drawdown_snapshot
                        lines.extend(drawdown_snapshot(name, payload, panel))
                        content = f"{name}_drawdown"
                    elif observed.get("tool") == "calculate_valuation":
                        lines.extend(valuation_panel(name, payload))
                        content = f"{name}_model"
                    elif selected_graph_rows and agent_edit is None:
                        lines.extend(await _visual_program(
                            name, panel, request.question, None, "", [], selected_graph_rows,
                            model=active_model, check=check,
                        ))
                        content = f"{name}_content"
                    elif observed.get("tool") == "calculate_monthly_index_changes" and payload.get("latest"):
                        lines.extend(index_change_panel(name, payload, panel.dataset))
                        content = f"{name}_index_changes"
                    elif observed.get("tool") == "compare_monthly_series" and payload.get(panel.dataset):
                        lines.extend(monthly_comparison_panel(name, observed, panel))
                        content = f"{name}_monthly"
                    elif ranking:
                        lines.extend(ranking)
                        content = f"{name}_kospi_ranking"
                    else:
                        content = relationship_panel(payload, panel) if panel.plot == "relationship" else None
                        content = content or observation_panel(observations, panel, extended_charts=bool(request.supportsExtendedCharts))
                        if agent_edit is not None and content in (
                            'Text("요청한 조사 자료를 확인할 수 없습니다.")',
                            'Text("표시할 관측값이 없습니다.")',
                        ):
                            raise ValueError(
                                "observation 패널에 유효한 observation_id와 dataset을 찾을 수 없습니다. "
                                "현재 턴에서 받은 observationId를 확인하거나, SEC 공시·XBRL·그래프 비교표는 type='visual'에 openui(Table/Link)를 작성해 주세요."
                            )
                    metadata["analysisAt"] = datetime.now(UTC).isoformat()
                elif panel.type == "symbol":
                    ticker_ref = _ticker_binding(parts, state, ticker, name, lines)
                    content = f'SymbolSearch({ticker_ref},[],"종목 검색")'
                elif panel.type == "earnings_scenario":
                    lines.extend(scenario_view(name, panel, scenario_bindings, parts))
                    content = f"{name}_scenario"
                elif panel.type == "valuation":
                    ticker = (panel.ticker or default_ticker or "").upper()
                    price, sec = await asyncio.gather(
                        read(PriceQuery(ticker=ticker, count=2)),
                        read(SecQuery(ticker=ticker)),
                    )
                    matched = trailing_eps(price, sec)
                    stamp = datetime.now(UTC).isoformat()
                    if panel.valuation_basis == "implied_eps":
                        lines.extend(implied_eps_view(name, price, sec, panel.baseline_multiple))
                        content = f"{name}_implied"
                    else:
                        coverage = eps_coverage(price, sec)
                        summary = _valuation_summary(matched, stamp=stamp) + coverage
                        content = f"Markdown({_literal(summary)})"
                    metadata.update(
                        {"source": "Yahoo Finance · SEC EDGAR", "analysisAt": stamp}
                    )
                    if plan.synthesize_evidence:
                        evidence.append(
                            {
                                "title": panel.title,
                                "source": "Yahoo Finance · SEC EDGAR",
                                "valuation": matched,
                            }
                        )
                elif price_detail:
                    items = price_evidence_view(
                        snapshot, price_detail,
                        indicator=panel.indicators[0].name if len(panel.indicators) == 1 else None,
                        threshold=panel.indicator_threshold, relation=panel.threshold_relation,
                        limit=panel.limit or 5,
                        months=panel.price_months,
                    )
                    metadata["analysisAt"] = datetime.now(UTC).isoformat()
                    content = f"Col([{','.join(items)}])"
                elif sec_fiscal:
                    fiscal_title, items = fiscal_view(
                        sec_fiscal, ticker, snapshot, count=panel.fiscal_years,
                        through=panel.fiscal_through.isoformat() if panel.fiscal_through else None,
                    )
                    panel_title = fiscal_title
                    title = f"Title({_literal(fiscal_title)})"
                    metadata.pop("asOf", None)
                    metadata["title"] = fiscal_title
                    content = f"Col([{','.join(items)}])"
                elif panel.type == "prose" and agent_edit is not None:
                    if not panel.visualization.strip():
                        raise ValueError("본문 패널에 표시할 텍스트를 입력해 주세요.")
                    binding, content = rich_text_block(name, panel_title, panel.visualization)
                    lines.append(binding)
                elif panel.type == "prose":
                    instruction, section_brief = request.question, panel.visualization
                    if overview_ticker and not re.search(r"분기|위험|quarter|risk", panel.title, re.I):
                        instruction = (
                            f"Introduce {overview_ticker}'s main businesses, products and relevant changes in prose. "
                            "Use the supplied SEC filing excerpts and cite their original links. "
                            "This block is the business introduction; its companion financial table and chart are rendered separately."
                        )
                        section_brief = ""
                    response = await active_model.ainvoke([
                        SystemMessage(content=NARRATIVE_PROMPT),
                        HumanMessage(content=_literal({
                            "question": original_question or request.question,
                            "instruction": instruction,
                            "section": panel.title,
                            "brief": section_brief,
                            "research": brief,
                            "references": reference_context,
                            "observations": {
                                key: {
                                    **_synthesis_observation(observation, "rows"),
                                    "arguments": observation["args"],
                                }
                                for key, observation in list(observations.items())[:6]
                            },
                            **graph_context,
                        })),
                    ])
                    prose = response.text.strip()[:2400]
                    if not prose:
                        raise ValueError("캔버스에 표시할 본문을 작성하지 못했습니다.")
                    binding, content = rich_text_block(name, panel_title, prose)
                    lines.append(binding)
                elif panel.type == "visual":
                    if isinstance(query, SecQuery) and quarterly_segment_request(" ".join((request.question, panel.title, panel.visualization or ""))) and not snapshot.get("quarterlySegments"):
                        raise validation_failure(render(parts) if parts else "root = Col([])",
                                                 ["요청한 단일 분기 사업부 관측값을 확보하지 못했습니다. 공시 기간과 자료 범위를 확인해 주세요."],
                                                 code="data_unavailable")
                    if reused and isinstance(query, FredQuery) and panel.plot == "table":
                        limit = panel.limit or 12
                        rows = f'@Each(@Take(@Sort({data_name}.rows,"date"),-{limit}),"row",[row.date,row.value])'
                        lines.append(
                            f'{name}_content = {data_name}.status == "loading" ? Text("지표를 조회 중입니다.") : '
                            f'{data_name}.error ? Text({data_name}.error) : @Count({data_name}.rows) > 0 ? '
                            f'Col([Caption({data_name}.unit),Table(["관측일","값"],{rows})]) : Text("표시할 관측값이 없습니다.")'
                        )
                    else:
                        lines.extend(
                            visual_lines or await _visual_program(
                                name,
                                panel,
                                request.question,
                                query,
                                data_name,
                                list(reachable_statements(parts, reused).values()) if reused
                                else lines or ([parts[data_name]] if data_name in parts else []),
                                (_bounded_evidence(snapshot) if "error" not in snapshot else snapshot)
                                if query else {"researchBrief": brief, **graph_context},
                                model=active_model,
                                check=check,
                            )
                        )
                    content = f"{name}_content"
                    metadata["analysisAt"] = datetime.now(UTC).isoformat()
                elif rsi_period is not None:
                    period_ref = (
                        f"${name}_rsiPeriod" if "$rsiPeriod" in parts else "$rsiPeriod"
                    )
                    lines.extend(
                        [
                            f"{period_ref} = {rsi_period}",
                            f"{display} = ResearchCanvasRsi({data_name},{period_ref})",
                        ]
                    )
                    lines.append(
                        f'{settings} = Col([Slider({period_ref},2,50,1,"RSI 계산 기간","봉"),{display}])'
                    )
                    content = settings
                    # The planner can put both price and RSI in one panel. Preserve
                    # both views without duplicating a separate price chart.
                    if not panel.indicator_only and not any(
                        sibling is not panel and sibling.type == "price" and not sibling.indicator_only
                        and (sibling.ticker or default_ticker) == (panel.ticker or default_ticker)
                        and sibling.interval == panel.interval and sibling.count == panel.count
                        for sibling in plan.panels
                    ) and not any(f"FinancialChartPlot({data_name})" in line for line in parts.values()):
                        content = f"Col([FinancialChartPlot({data_name}),{settings},{price_provenance(data_name)}])"
                elif isinstance(query, PriceQuery):
                    if (
                        panel.indicator_only
                        and len(panel.indicators) == 1
                        and panel.indicators[0].name in {"MACD", "ATR"}
                    ):
                        indicator = panel.indicators[0]
                        lines.append(f"{display} = {_indicator_plot(data_name, indicator)}")
                        notes = [
                            f'{data_name}.error ? Text({data_name}.error) : {display}',
                            price_provenance(data_name),
                        ]
                        if indicator.name == "ATR":
                            n = int(indicator.request().parameters["timeperiod"])
                            bars = f"{data_name}.bars"
                            origin = f"{data_name}.origin"
                            notes.extend([
                                f'@Count({bars}) > 0 && {origin}.availableHistory ? '
                                f'Caption("산출용 선행 기간 " + {origin}.date + " ~ " + @First({bars}).time + '
                                f'" 직전까지 · " + ({origin}.availableHistory - @Count({bars})) + "봉 · 완료봉 기준") : Caption("")',
                                f'Text("ATR({n})은 가격 변동폭입니다. 첫 봉은 이전 종가가 없어 제외합니다. '
                                f'둘째 봉부터 고가−저가, 고가와 직전 봉 종가의 차이, 저가와 직전 봉 종가의 차이 중 '
                                f'절댓값이 가장 큰 값이 TR입니다. 첫 {n}개 TR의 평균으로 시작해 '
                                f'이후 직전 ATR에 (TR−직전 ATR)÷{n}을 더합니다(Wilder). '
                                f'시세 제공처·수정 방식·선행 기간에 따라 값이 달라집니다.")',
                            ])
                        notes.insert(
                            0,
                            f'Caption({data_name}.currency ? "단위 " + {data_name}.currency : "")',
                        )
                        lines.append(f"{settings} = Col([{','.join(notes)}])")
                        content = settings
                    else:
                        lines.append(
                            f"{display} = FinancialChartPlot({data_name})"
                        )
                        content = f"Col([{display},{price_provenance(data_name)}])"
                elif isinstance(query, SecQuery) and (metric_view := sec_metric_view(request.question, data_name)):
                    if panel.fiscal_view and not sec_fiscal:
                        fiscal_title = f"{ticker} 분기 공시 실적"
                        panel_title = fiscal_title
                        title = f"Title({_literal(fiscal_title)})"
                        metadata["title"] = fiscal_title
                    content = metric_view
                elif isinstance(query, FredQuery) and points:
                    # Freeze the observations used by the answer, including on reopen.
                    note = fred_note(query.series, snapshot)
                    unit = fred_unit(query.series, snapshot)
                    fmt = "percent" if unit in {"%", "Percent"} else "number"
                    items = [f"Caption({_literal(note)})"]
                    if len(points) > 1:
                        lines.append(f'{display} = Chart("line",{_literal(points)},"date",["value"],"{fmt}")')
                        items.append(display)
                    table_rows = [[r["date"], r["value"]] for r in points]
                    headers = ["관측일", f"{query.series} ({unit})"]
                    lines.append(f"{settings} = Table({_literal(headers)},{_literal(table_rows)})")
                    items.append(settings)
                    items.append(f'Link("FRED {query.series}","https://fred.stlouisfed.org/series/{query.series}")')
                    content = f"Col([{','.join(items)}])"
                    metadata["analysisAt"] = datetime.now(UTC).isoformat()
                elif isinstance(query, FredQuery) and points == []:
                    content = f'ResearchCanvasData("fred",{data_name})'
                elif isinstance(query, FredQuery) and panel.fred_display != "table":
                    lines.append(f"{display} = {_fred_plot(data_name)}")
                    table = f'ResearchCanvasData("fred",{data_name})'
                    details = [
                        f'{data_name}.unit ? Caption("단위 " + {data_name}.unit) : Caption("")',
                        f'{data_name}.frequency ? Caption("관측 빈도 " + {data_name}.frequency) : Caption("")',
                        display,
                    ]
                    if panel.fred_display == "chart_and_table":
                        details.append(f'Col([Title("관측값 표"),{table}])')
                    lines.append(f"{settings} = Col([{','.join(details)}])")
                    content = f'{data_name}.error ? {table} : {settings}'
                elif query:
                    lines.append(
                        f'{display} = ResearchCanvasData("{query.type}",{data_name})'
                    )
                    content = display
                else:
                    raise ValueError("패널에 조회 조건이 필요합니다.")

                if query and not (sec_fiscal or price_detail or points):
                    metadata["query"] = query.model_dump(exclude_none=True)
                    controls = []
                    if isinstance(query, PriceQuery) and rsi_period is None and not reused:
                        controls.append(f'SymbolSearch({ticker_ref},[],"종목")')
                        if count_ref.startswith("$"):
                            counts = sorted({60, 120, 200, query.count})
                            choices = _literal([str(count) for count in counts])
                            controls.append(
                                f'Select({count_ref},{choices},"조회 기간 (봉)")'
                            )
                    controls.append(f'Button("데이터 새로고침",Action([@Run({data_name})]))')
                    lines.append(f"{query_panel} = Col([{','.join([*controls, content])}])")
                    content = query_panel
                body = content if panel.type == "prose" else f"Card([{title},{content}])"
                lines.append(f"{name} = {body}")
                try:
                    delta = await stage(parts, [name], lines, allow_repair=panel.type == "visual")
                except CanvasBlockLimitError:
                    raise
                except CanvasProgramValidationError:
                    raise
                except ValueError:
                    if not brief or panel.type != "visual":
                        raise
                    # A malformed generated view must not discard the verified research.
                    lead = research_lead(brief) or brief[:900]
                    limitation = "요청한 시각화의 형식 검증에 실패해 조사 결과를 본문으로 표시합니다."
                    binding, content = rich_text_block(name, panel_title, f"{limitation}\n\n{lead}")
                    lines = [binding, f"{name} = {content}"]
                    query = None
                    metadata.pop("query", None)
                    delta = await stage(parts, [name], lines)
                if (
                    rendered_prices is not None and panel.type == "price" and not price_detail
                    and isinstance(observed_query, PriceQuery) and snapshot.get("bars")
                ):
                    # Return exactly the displayed bar window to the agent that writes the answer.
                    bars = snapshot["bars"]
                    price_evidence = {
                        "ticker": observed_query.ticker, "interval": observed_query.interval,
                        "count": len(bars), "currency": snapshot.get("currency"),
                        "autoAdjust": snapshot.get("auto_adjust"),
                        "firstBar": bars[0], "lastBar": bars[-1],
                    }
                    if displayed_rsi:
                        price_evidence["rsi"] = displayed_rsi
                    if readings := latest_indicators(snapshot):
                        price_evidence["indicators"] = readings
                    rendered_prices[query.model_dump_json()] = price_evidence
                if emit:
                    names = [name]
                    declarations = statements(delta)
                    if query:
                        names.append(query_panel)
                    if display in declarations:
                        names.append(display)
                    if rsi_period is not None:
                        names.append(settings)
                    emit_patch(
                        delta,
                        blocks=[{**metadata, "statement": item} for item in names],
                    )
                    panel_program = "\n".join(
                        reachable_statements(parts, name).values()
                    )
                    panel_notes.append(
                        _panel_completion(
                            panel_title, panel, panel_program, None if sec_fiscal or price_detail else query,
                            snapshot, verified_fred=verified_request in FRED_CHART_SERIES,
                        )
                    )
            return evidence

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

        if plan.panels and all(p.type == "observation" and (p.plot == "contribution" or observations.get(p.observation_id or "", {}).get("tool") in ("read_offshore_usd_credit", "compare_monthly_series")) for p in plan.panels):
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
                            "retryable": not isinstance(error, CanvasBlockLimitError)}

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
