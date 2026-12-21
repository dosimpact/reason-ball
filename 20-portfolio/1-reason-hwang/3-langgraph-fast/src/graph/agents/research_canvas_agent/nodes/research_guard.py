"""Tool execution guard, evidence normalization, and result types for deep research."""

from __future__ import annotations

import asyncio
import json
import math
import re
import sys
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, timedelta
from typing import TYPE_CHECKING

from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langgraph.types import Command

from domains.research_canvas.data import ResearchCanvasDataError

from ..schemas import FredQuery, PriceQuery
from ..tools.prompt_catalog import MAX_CATALOG_CALLS, canvas_prompt_catalog
from .diagnostics import log_failure, tool_call_id

if TYPE_CHECKING:
    from ..schemas import ResearchCanvasQuery
    from .research_loop import ResearchLoopContext, ResearchLoopState

_DEFAULT_MAX_READS = 16
_DEFAULT_MAX_EDIT_ATTEMPTS = 3
_DEFAULT_POST_EDIT_SUMMARY_SECONDS = 8
_DEFAULT_MAX_TOOL_RESULT = 24_000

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
    "analyze_derived_series": "파생 비율·Z-score 시계열 분석",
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


def _limit(name: str, default: int | float):
    module = sys.modules.get(f"{__package__}.deep_research")
    return getattr(module, name, default) if module is not None else default


@dataclass(frozen=True)
class ResearchResult:
    brief: str
    observations: dict[str, dict]
    completed: bool = True
    summary_pending: bool = False


@dataclass(frozen=True)
class PreparedResearch:
    dependencies: ResearchLoopContext
    state: ResearchLoopState
    deadline: float
    finish: Callable[[BaseMessage], ResearchResult]
    fail: Callable[[Exception], ResearchResult]
    pilot: Callable[[], Awaitable[BaseMessage]] | None = None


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
    segments = [
        row for row in _rows(snapshot, "annualSegments")
        if _iso_day(row.get("periodEnd")) and _number(row.get("value")) and _url(row.get("filingUrl"))
    ]
    latest_periods = sorted({row["periodEnd"] for row in segments}, reverse=True)[:2]
    return {
        "status": "ready",
        "asOf": max(row["periodEnd"] for row in [*rows, *quarters]),
        "rows": rows[:24],
        "quarterlySegments": quarters[:32],
        "annualSegments": [
            {key: row.get(key) for key in ("periodEnd", "member", "segment", "value", "unit", "filingUrl")}
            for row in segments if row["periodEnd"] in latest_periods
        ][:32],
        "coverage": "Latest period in the service snapshot. A filing feed check is required before claiming it is the issuer's latest public filing.",
    }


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


def _build_observation(query: ResearchCanvasQuery, snapshot: dict, metadata: dict | None = None) -> dict:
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
            limit_reached = self.edit_attempts >= _limit("_MAX_EDIT_ATTEMPTS", _DEFAULT_MAX_EDIT_ATTEMPTS)
        else:
            limit_reached = name != "write_todos" and self.reads >= _limit("_MAX_READS", _DEFAULT_MAX_READS)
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
        except Exception:
            self._emit_activity(call_id, name, "error", "실행 중단")
            raise
        except asyncio.CancelledError:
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
        summary_seconds = _limit("_POST_EDIT_SUMMARY_SECONDS", _DEFAULT_POST_EDIT_SUMMARY_SECONDS)
        return max(0.0, self.edit_validated_at + summary_seconds - time.monotonic())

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
        max_tool_result = _limit("_MAX_TOOL_RESULT", _DEFAULT_MAX_TOOL_RESULT)
        if len(json.dumps(content, ensure_ascii=False)) > max_tool_result:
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
            if len(json.dumps(content, ensure_ascii=False)) > max_tool_result:
                return result.model_copy(update={"content": "Data exceeded the research preview limit; "
                    f"use {observation_id} for verified rows and avoid unsupported numeric claims."})
        return result.model_copy(update={"content": json.dumps(content, ensure_ascii=False)})
