"""Run a bounded model and tool loop for canvas research and edits."""

from __future__ import annotations

import asyncio
import json
import math
import os
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, timedelta
from typing import TYPE_CHECKING, Annotated, Literal

from langchain.agents.middleware import TodoListMiddleware
from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_core.tools import tool
from langgraph.constants import CONFIG_KEY_CHECKPOINTER
from langgraph.errors import GraphRecursionError
from langgraph.prebuilt import ToolNode
from langgraph.runtime import Runtime
from langgraph.types import Command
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
from .diagnostics import log_failure, tool_call_id
from .openui.edit_validation import edit_deadline
from .openui.panels.sec_fiscal_views import _quarter_slots
from .provider_tool_search import ResearchToolSearch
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
_SPECIALIST_ACTIVITY = {
    "read_macro_measure": "금융 여건·금리 비교 자료",
    "compare_conditional_monthly_returns": "거시 조건별 월간 상대성과",
    "compare_liquidity_stocks": "유동성 잔액 공통 기간 비교",
    "reconcile_eps": "희석 EPS 검증",
    "research_cash_flows": "현금흐름·비교 평가",
    "calculate_valuation": "가치평가 계산",
    "compare_monthly_series": "월별 시계열 공통기간 비교",
    "calculate_monthly_index_changes": "월별 물가지수 전년·전월 대비 변화",
    "analyze_monthly_threshold": "월별 기준선과 전월 방향 분석",
    "compare_market_strength": "종목 간 상대강도",
    "read_series_window": "시계열 관측 기간과 기준선 교차",
    "calculate_series_changes": "FRED 시계열 변화",
    "calculate_usd_net_liquidity": "연준 순유동성",
    "read_offshore_usd_credit": "BIS 역외 달러 신용",
    "futures_positioning": "CFTC 선물 포지션",
    "kospi_drawdowns": "코스피 연간 최대낙폭",
    "fundsmith_filing": "Fundsmith 13F 공시",
    "calculate_volume_profile": "가격대별 거래량",
    "read_qualitative_references": "공개 참고자료",
}
_TOOL_ACTIVITY = {
    **_SPECIALIST_ACTIVITY,
    "canvas_prompt_catalog": "분석 규칙 카탈로그",
    "list_fred_series": "FRED 시계열 목록",
    "read_fred_series": "FRED 시계열 조회",
    "read_fred_series_batch": "FRED 다중 시계열 일괄 조회",
    "read_company_filings": "기업 공시 조회",
    "read_sec_quarters": "SEC 분기 실적 조회",
    "collect_missing_sec_filings": "누락된 SEC 공시 수집",
    "read_filing_report": "기업 공시 원문 확인",
    "list_sec_filings": "저장된 SEC 공시 목록 조회",
    "get_sec_filing_content": "저장된 SEC 공시 원문 조회",
    "search_sec_lexical_pilot": "SEC 어휘 그래프 파일럿 검색",
    "graph_search_evidence_sec": "SEC 공시 그래프 검색",
    "graph_query_xbrl_facts_sec": "공시 그래프 XBRL 수치 조회",
    "read_market_closes": "시장 종가 조회",
    "edit_canvas": "캔버스 편집",
    "add_canvas_template": "캔버스 템플릿 추가",
}

_EDIT_TOOLS = {"edit_canvas", "add_canvas_template"}

_Symbol = Annotated[str, Field(pattern=r"^[A-Za-z0-9.^=_-]{1,40}$")]
_Series = Annotated[str, Field(pattern=r"^[A-Za-z0-9_]{1,80}$")]


@dataclass(frozen=True)
class ResearchResult:
    brief: str
    observations: dict[str, dict]
    completed: bool = True
    summary_pending: bool = False


def _iso_day(value: object) -> bool:
    if not isinstance(value, str) or len(value) != 10:
        return False
    try:
        return date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def _number(value: object) -> bool:
    return type(value) is int or (type(value) is float and math.isfinite(value))


def _label(value: object, limit: int = 200) -> str | None:
    return value.strip()[:limit] or None if isinstance(value, str) else None


def _url(value: object) -> str | None:
    if isinstance(value, str) and re.fullmatch(r"https://[^\s<>]{1,480}", value):
        return value
    return None


def _rows(snapshot: dict, key: str) -> list[dict]:
    records = snapshot.get(key)
    return [row for row in records if isinstance(row, dict)] if isinstance(records, list) else []


def _time_series(snapshot: dict, key: str, time_key: str, value_key: str) -> dict:
    unit = _label(snapshot.get("currency") if key == "bars" else snapshot.get("unit"))
    rows = [
        {"date": row[time_key], value_key: row[value_key]}
        for row in _rows(snapshot, key)
        if _iso_day(row.get(time_key)) and _number(row.get(value_key))
    ]
    if not rows or not unit:
        return {
            "status": "no_data",
            "reason": "No dated numeric observations with a confirmed unit.",
        }
    rows.sort(key=lambda row: row["date"])
    return {
        "status": "ready",
        "unit": unit,
        "firstObservation": rows[0],
        "asOf": rows[-1]["date"],
        "observationCount": len(rows),
        "rows": rows[-16:],
    }


def _sec_rows(snapshot: dict) -> dict:
    rows = []
    for row in _rows(snapshot, "rows"):
        unit = _label(row.get("unit"))
        metric = _label(row.get("metric"))
        if (
            metric
            and unit
            and _number(row.get("value"))
            and _iso_day(row.get("periodEnd"))
        ):
            rows.append({
                "metric": metric,
                "unit": unit,
                "value": row["value"],
                "periodStart": row.get("periodStart") if _iso_day(row.get("periodStart")) else None,
                "periodEnd": row["periodEnd"],
                "filed": row.get("filed") if _iso_day(row.get("filed")) else None,
                "form": _label(row.get("form"), 12),
                "fiscalQuarter": _label(row.get("fiscalQuarter"), 8),
                "fiscalYear": row.get("fiscalYear") if isinstance(row.get("fiscalYear"), int) else None,
                "filingUrl": _url(row.get("filingUrl")),
                **({"accession": row["accession"]} if row.get("accession") else {}),
                **({"quarterlySource": "secEarningsExhibit"} if row.get("quarterlySource") == "secEarningsExhibit" else {}),
            })
    currency = _label(snapshot.get("currency"), 8)
    if not currency and str(snapshot.get("source", "")).startswith("SEC EDGAR"):
        currency = "USD"
    for row in _rows(snapshot, "annualFinancials"):
        if not _iso_day(row.get("periodEnd")):
            continue
        for metric in ("revenue", "operatingIncome", "netIncome", "dilutedEps"):
            value = row.get(metric)
            unit = currency
            if metric == "dilutedEps":
                unit = f"{currency}/shares" if currency else None
            if _number(value) and unit:
                rows.append({
                    "metric": metric,
                    "periodEnd": row["periodEnd"],
                    "value": value,
                    "unit": unit,
                    "form": "annual",
                    "filingUrl": _url(row.get("filingUrl")),
                })
    quarters = [
        {key: row.get(key) for key in ("tag", "axis", "member", "label", "value", "unit", "periodStart", "periodEnd", "filed", "filingUrl", "reportDate", "form", "periodRole")}
        for row in _rows(snapshot, "quarterlySegments")
        if row.get("axis") == "StatementBusinessSegmentsAxis" and row.get("unit") == "USD"
        and _number(row.get("value")) and _iso_day(row.get("periodStart"))
        and _iso_day(row.get("periodEnd")) and _url(row.get("filingUrl"))
    ]
    quarters.sort(key=lambda row: (row["periodEnd"], row.get("member") or ""), reverse=True)
    if not rows and not quarters:
        return {"status": "no_data", "reason": "No dated reported figures with confirmed units."}
    rows.sort(key=lambda row: row["periodEnd"], reverse=True)
    segments = [row for row in _rows(snapshot, "annualSegments")
                if _iso_day(row.get("periodEnd")) and _number(row.get("value")) and _url(row.get("filingUrl"))]
    latest_periods = sorted({row["periodEnd"] for row in segments}, reverse=True)[:2]
    return {"status": "ready", "asOf": max(row["periodEnd"] for row in [*rows, *quarters]), "rows": rows[:24],
            "quarterlySegments": quarters[:32],
            "annualSegments": [{key: row.get(key) for key in ("periodEnd", "member", "segment", "value", "unit", "filingUrl")}
                               for row in segments if row["periodEnd"] in latest_periods][:32],
            "coverage": "Latest period in the service snapshot. A filing feed check is required before claiming it is the issuer's latest public filing."}


def _annual_financial_evidence(snapshot: dict, years: int) -> dict:
    currency = _label(snapshot.get("currency"), 8)
    source = _label(snapshot.get("source"))
    if not currency and source and source.startswith("SEC EDGAR"):
        currency = "USD"
    periods = {
        row["periodEnd"]: {
            "periodEnd": row["periodEnd"],
            "revenueBillions": row["revenue"] / 1e9,
            "operatingIncomeBillions": row["operatingIncome"] / 1e9 if _number(row.get("operatingIncome")) else None,
            "operatingMarginPct": row["operatingMarginPct"] if _number(row.get("operatingMarginPct")) else None,
            "filed": row["filed"] if _iso_day(row.get("filed")) else None,
            "filingUrl": row["filingUrl"],
        }
        for row in _rows(snapshot, "annualFinancials")
        if currency and _iso_day(row.get("periodEnd"))
        and _number(row.get("revenue")) and _url(row.get("filingUrl"))
    }
    rows = [periods[end] for end in sorted(periods)[-years:]]
    return {
        "status": "ready" if rows else "no_data",
        "evidenceKind": "annual_company_financials",
        "source": source,
        "sourceUrl": rows[-1]["filingUrl"] if rows else None,
        "asOf": rows[-1]["periodEnd"] if rows else None,
        "frequency": "annual",
        "unit": currency,
        "fieldUnits": {
            "revenueBillions": f"billion {currency}", "operatingIncomeBillions": f"billion {currency}",
            "operatingMarginPct": "%",
        } if currency else {},
        "rows": rows,
        "sources": [{"id": row["periodEnd"], "url": row["filingUrl"]} for row in rows],
        "requestedCount": years,
        "observationCount": len(rows),
        "missingCount": years - len(rows),
        "scopeNote": (
            f"{years}개 회계연도 요청 · 출처로 확인된 연간 연결 매출 {len(rows)}개. "
            "영업이익과 영업이익률은 비교 가능한 보고 수치가 있는 경우에만 표시합니다."
        ),
    }


class _ResearchTools:
    """Restrict both model-visible tools and tool execution to this request's allowlist."""

    def __init__(
        self,
        names: set[str],
        evidence_names: set[str],
        recorded_names: set[str],
        status: Callable[[str], None],
        writer: Callable[[dict], None] | None,
        collection_available: Callable[[], bool],
    ):
        self.names = names
        self.evidence_names = evidence_names
        self.recorded_names = recorded_names
        self.status = status
        self.writer = writer
        self.collection_available = collection_available
        self.observations: dict[str, dict] = {}
        self.pilot_filing_synthesis: list[dict] | None = None
        self._observation_ids: dict[str, str] = {}
        self._next_observation_id = 1
        self.reads = 0
        self.synthesis_at = float("inf")
        self.catalog_reads = 0
        self.edit_attempts = 0
        self.validated_edit = False
        self.followup_edit = False
        self.edit_validated_at: float | None = None
        self.on_edit_validated: Callable[[], None] | None = None
        self.recovered_edit: ResearchResult | None = None
        self.has_evidence = False
        self.sec_rechecks: dict[str, tuple] = {}
        self.attempted_evidence = False
        self.valuation_error: str | None = None
        self.finalizing = False
        self.finalization_tools: set[str] = set()

    def available_tools(self, tools, messages, todos):
        if not self.finalizing:
            last_edit = next(
                (message for message in reversed(messages)
                 if isinstance(message, ToolMessage) and message.name in _EDIT_TOOLS),
                None,
            )
            last = self._read_tool_result(last_edit)
            if last.get("status") == "staged" or (last.get("status") == "rejected" and last.get("retryable") is False):
                self.finalizing = True
                if any(todo["status"] != "completed" for todo in todos):
                    self.finalization_tools.add("write_todos")
        names = self.finalization_tools if self.finalizing else self.names
        return [
            candidate for candidate in tools
            if candidate.name in names
            and (candidate.name != canvas_prompt_catalog.name or self.catalog_reads < MAX_CATALOG_CALLS)
            and (candidate.name != "collect_missing_sec_filings" or self.collection_available())
        ]

    async def awrap_tool_call(self, request, handler):
        name = request.tool_call["name"]
        call_id = request.tool_call["id"]
        if call_id in request.state["todo_errors"]:
            return request.state["todo_errors"][call_id]
        names = self.finalization_tools if self.finalizing else self.names
        editing = name in _EDIT_TOOLS
        last_message = request.state["messages"][-1]
        if (editing or name == "list_sec_filings") and isinstance(last_message, AIMessage) and any(
            call["name"] == "collect_missing_sec_filings" for call in last_message.tool_calls
        ):
            return ToolMessage(
                content=json.dumps({"status": "rejected", "code": "filing_reread_required", "retryable": True}),
                name=name,
                tool_call_id=call_id,
            )
        catalog = name == canvas_prompt_catalog.name
        if catalog:
            limit_reached = self.catalog_reads >= MAX_CATALOG_CALLS
        elif editing:
            limit_reached = self.edit_attempts >= _MAX_EDIT_ATTEMPTS
        else:
            limit_reached = name != "write_todos" and self.reads >= _MAX_READS
        if name not in names or limit_reached:
            if editing:
                reason = "tool_unavailable" if name not in names else "edit_attempt_limit"
                log_failure(f"{name}_failed", stage="check_tool_availability", reason=reason, tool_call_id=call_id)
            return ToolMessage(
                content="Tool unavailable or call limit reached. Finalize from the verified results.",
                name=name,
                tool_call_id=call_id,
                status="error",
            )
        if name == "write_todos":
            self.finalization_tools.discard(name)
            result = await handler(request)
            if isinstance(result, Command) and isinstance(result.update, dict):
                if self.writer is not None:
                    self.writer({"type": "todos", "todos": result.update["todos"]})
                else:
                    self.status("조사 항목과 확인 범위를 정리하고 있습니다.")
            return result
        if editing:
            self.edit_attempts += 1
        elif catalog:
            self.catalog_reads += 1
        else:
            self.reads += 1
        self.attempted_evidence |= name in self.evidence_names
        if self.writer is not None:
            self._emit_activity(call_id, name, "running", "실행 중")
        elif name in _SPECIALIST_ACTIVITY:
            self.status(f"{_SPECIALIST_ACTIVITY[name]} 자료를 확인하고 있습니다.")
        token = tool_call_id.set(call_id) if editing else None
        try:
            result = await handler(request)
        except ResearchCanvasDataError:
            result = ToolMessage(
                content="The source did not return observations for this request.",
                name=name,
                tool_call_id=call_id,
                status="error",
            )
        except (Exception, asyncio.CancelledError):
            self._emit_activity(call_id, name, "error", "실행 중단")
            raise
        finally:
            if token is not None:
                tool_call_id.reset(token)
        if editing and isinstance(result, ToolMessage) and result.status == "error":
            log_failure(f"{name}_failed", stage="tool_execution", reason="tool_error", tool_call_id=call_id)
        evidence = self._read_tool_result(result)
        if name == "calculate_valuation" and evidence.get("status") in {"invalid", "no_solution"}:
            self.valuation_error = evidence.get("error")
            inputs = evidence.get("inputs") or {}
            # Retain editable parameters, never treat a rejected estimate as numerical evidence.
            if (inputs.get("method") == "ddm" and inputs.get("dividend_per_share")
                    and inputs.get("growth_pct") is not None and inputs.get("terminal_growth_pct") is not None
                    and inputs["discount_pct"] <= inputs["terminal_growth_pct"]):
                self.observations["rejected_ddm"] = {"tool": name, "payload": evidence}
        if editing and evidence.get("status") == "staged":
            self.validated_edit = True
            if self.edit_validated_at is None:
                self.edit_validated_at = time.monotonic()
                if self.followup_edit and self.on_edit_validated is not None:
                    self.on_edit_validated()
        if editing and (evidence.get("status") == "staged" or (evidence.get("status") == "rejected" and evidence.get("retryable") is False)):
            self.finalizing = True
            if any(todo["status"] != "completed" for todo in request.state.get("todos", [])):
                self.finalization_tools.add("write_todos")
        pilot_trace = None
        if name == "search_sec_lexical_pilot" and "generationId" in evidence:
            pilot_trace = {"generationId": evidence["generationId"], "mode": evidence["mode"],
                           **evidence.get("trace", {})}
        if isinstance(result, ToolMessage) and (
            result.status == "error"
            or evidence.get("status") in (
                "error", "rejected", "invalid", "no_data", "source_unavailable", "unavailable",
                "not_collected", "no_solution",
            )
        ):
            self._emit_activity(call_id, name, "error", "실행 결과를 확인해 주세요", pilot_trace)
        else:
            self._emit_activity(call_id, name, "success", "완료", pilot_trace)
        if name not in self.evidence_names or not evidence:
            return result
        return self._record_evidence(request, result, evidence)

    def summary_timeout(self) -> float | None:
        if not self.followup_edit or self.edit_validated_at is None or self.sec_rechecks:
            return None
        return max(0.0, self.edit_validated_at + _POST_EDIT_SUMMARY_SECONDS - time.monotonic())

    def _emit_activity(self, call_id: str, name: str, status: str, message: str, pilot_trace=None) -> None:
        if self.writer is not None:
            self.writer({
                "type": "status",
                "message": f"{_TOOL_ACTIVITY.get(name, name)} {message}",
                "activity": {"id": call_id, "name": name, "status": status,
                             **({"secPilot": pilot_trace} if pilot_trace else {})},
            })

    @staticmethod
    def _read_tool_result(result) -> dict:
        if not isinstance(result, ToolMessage) or not isinstance(result.content, str):
            return {}
        try:
            payload = json.loads(result.content)
        except ValueError:
            return {}
        return payload if isinstance(payload, dict) else {}

    def mark_sec_rechecked(self, ticker: str, read_args: tuple) -> None:
        if self.sec_rechecks.get(ticker) == read_args:
            del self.sec_rechecks[ticker]

    def refresh_sec_observations(self, ticker: str) -> None:
        stale = {
            observation_id
            for observation_id, observation in self.observations.items()
            if observation["tool"] in {"read_company_filings", "read_filing_report", "read_sec_quarters"}
            and observation["payload"].get("ticker") == ticker
        }
        for observation_id in stale:
            del self.observations[observation_id]
        if stale:
            self.has_evidence = bool(self.observations)
            self._observation_ids = {
                identity: observation_id for identity, observation_id in self._observation_ids.items()
                if observation_id not in stale
            }

    def _register_observation(self, tool_name: str, args: dict, evidence: dict) -> str:
        identity = json.dumps([tool_name, args], sort_keys=True, ensure_ascii=False)
        if identity not in self._observation_ids:
            observation_id = f"observation_{self._next_observation_id}"
            self._next_observation_id += 1
            self._observation_ids[identity] = observation_id
            self.observations[observation_id] = {
                "tool": tool_name,
                "args": args.copy(),
                "source": evidence.get("source") or evidence.get("sources"),
                "payload": evidence,
            }
        return self._observation_ids[identity]

    def _record_batch_fred(self, result: ToolMessage, evidence: dict) -> ToolMessage:
        items = evidence.get("items") or []
        if result.status != "success" or evidence.get("status") != "ready" or not items:
            return result
        self.has_evidence = True
        summaries = []
        for item in items:
            if not isinstance(item, dict) or item.get("status") != "ready" or not item.get("rows"):
                continue
            series = item["series"]
            observation_id = self._register_observation("read_fred_series", {"series": series}, item)
            rows = item["rows"]
            latest = rows[-1]
            previous = rows[-2] if len(rows) >= 2 else None
            year_cutoff = (date.fromisoformat(latest["date"]) - timedelta(days=360)).isoformat()
            year_ago = next((row for row in reversed(rows) if row["date"] <= year_cutoff), None)
            summaries.append({
                "series": series,
                "observationId": observation_id,
                "definition": item.get("definition"),
                "unit": item.get("unit"),
                "frequency": item.get("frequency"),
                "asOf": item.get("asOf"),
                "sourceUrl": item.get("sourceUrl"),
                "rowCount": len(rows),
                "latest": latest,
                "previous": previous,
                "first": rows[0],
                "yearAgo": year_ago,
            })
        payload = {
            "status": "ready" if summaries else "no_data",
            "series": summaries,
            "unavailable": evidence.get("unavailable") or {},
        }
        return result.model_copy(update={"content": json.dumps(payload, ensure_ascii=False)})

    def _record_evidence(self, request, result: ToolMessage, evidence: dict) -> ToolMessage:
        name = request.tool_call["name"]
        if name == "read_fred_series_batch":
            return self._record_batch_fred(result, evidence)
        if (
            result.status != "success"
            or evidence.get("status") != "ready"
            or not (
                evidence.get("rows") or evidence.get("quarterlySegments")
                or (name == "read_filing_report" and evidence.get("filing"))
                or (name == "calculate_monthly_index_changes" and evidence.get("changes"))
            )
        ):
            return result
        self.has_evidence = True
        if name not in self.recorded_names:
            return result

        if name == "search_sec_lexical_pilot":
            self.pilot_filing_synthesis = evidence.pop("filingSynthesis", None)

        args = request.tool_call["args"]
        observation_id = self._register_observation(name, args, evidence)
        content = {**self.observations[observation_id]["payload"], "observationId": observation_id}
        if len(json.dumps(content, ensure_ascii=False)) > _MAX_TOOL_RESULT:
            # The renderer receives all verified rows. Keep the model's evidence within its input budget.
            if name == "search_sec_lexical_pilot":
                # All identifiers and links remain visible even when quoted text is large.
                content["rows"] = [
                    {**row, "excerpt": row["excerpt"][:220],
                     "paths": [{**path, "quote": path["quote"][:180]} if "quote" in path else path
                               for path in row["paths"]]}
                    for row in evidence["rows"]
                ]
                content["trace"] = {"counts": evidence["trace"]["counts"]}
            if name == "graph_search_evidence_sec":
                # Detail hydration can return the same passage as a hit, supporting text and chunk.
                # Keep one copy in the research preview and the complete evidence for rendering.
                content["rows"] = [
                    {**{key: row[key] for key in (
                        "filingId", "ticker", "sourceUrl", "itemCode", "evidenceId", "citationStatus", "type",
                        "textOrigin", "sourceImageUrl",
                    ) if key in row},
                     **({"statementText": row["statementText"][:1200]} if row.get("statementText") else {}),
                     "text": str(row.get("text") or "")[:1200],
                     "supportingText": str(row.get("supportingText") or "")[:1800]}
                    for row in evidence["rows"]
                ]
            content["sampledDatasets"] = {}
            for key in ("rows", "changes", "horizons", "gross", "weeklyChanges", "windowChanges"):
                records = content.get(key)
                if isinstance(records, list) and len(records) > 12:
                    content["sampledDatasets"][key] = {"totalRows": len(records), "shown": "first 3 and last 9"}
                    content[key] = records[:3] + records[-9:]
            if len(json.dumps(content, ensure_ascii=False)) > _MAX_TOOL_RESULT:
                return result.model_copy(update={"content": "Data exceeded the research preview limit; "
                    f"use {observation_id} for verified rows and avoid unsupported numeric claims."})
        return result.model_copy(update={"content": json.dumps(content, ensure_ascii=False)})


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


@dataclass(frozen=True)
class PreparedResearch:
    dependencies: ResearchLoopContext
    state: ResearchLoopState
    deadline: float
    finish: Callable[[BaseMessage], ResearchResult]
    fail: Callable[[Exception], ResearchResult]
    pilot: Callable[[], Awaitable[BaseMessage]] | None = None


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
        return observation(query, await read(query), metadata)

    def observation(query: ResearchCanvasQuery, snapshot: dict, metadata: dict | None = None) -> dict:
        if not snapshot or snapshot.get("error") or snapshot.get("status") == "unavailable":
            return {
                "status": "source_unavailable",
                "reason": "The data provider did not return observations.",
            }
        if metadata:
            snapshot = {
                **snapshot,
                **{key: metadata[key] for key in ("unit", "frequency", "sourceUrl") if metadata.get(key)},
            }
        if isinstance(query, PriceQuery):
            evidence = _time_series(snapshot, "bars", "time", "close")
            bars = [bar for bar in _rows(snapshot, "bars") if _number(bar.get("volume"))]
            if bars:
                peak = max(range(len(bars)), key=lambda i: bars[i]["volume"])
                evidence["highestVolumeBar"] = {key: bars[peak].get(key) for key in ("time", "close", "volume")}
                if peak and bars[peak - 1].get("close"):
                    evidence["highestVolumeBar"]["previousClose"] = bars[peak - 1]["close"]
                    evidence["highestVolumeBar"]["previousSession"] = bars[peak - 1].get("time")
            evidence["currency"] = snapshot.get("currency")
            evidence["autoAdjust"] = snapshot.get("auto_adjust")
        elif isinstance(query, FredQuery):
            evidence = _time_series(snapshot, "rows", "date", "value")
        else:
            evidence = _sec_rows(snapshot)
        return {
            **evidence,
            "source": _label(snapshot.get("source")),
            "frequency": _label(snapshot.get("frequency")),
            "sourceUrl": _url(snapshot.get("sourceUrl") or snapshot.get("source_url")),
        }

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
            evidence = observation(query, snapshot)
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
            return observation(query, snapshot)
        slots = _quarter_slots(snapshot, quarters, metric, unit, through)
        rows = [row for _, row in slots if row is not None and _url(row.get("filingUrl"))]
        evidence = observation(query, {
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
        evidence = observation(query, snapshot)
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
