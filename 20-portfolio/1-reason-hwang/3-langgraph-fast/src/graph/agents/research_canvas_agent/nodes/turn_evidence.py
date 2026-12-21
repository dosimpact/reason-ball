"""Evidence sampling, synthesis, and panel completion helpers for Research Canvas."""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable

from domains.research_canvas.data import ResearchCanvasDataError

from ..schemas import FredQuery, PanelPlan, PriceQuery, ResearchCanvasQuery, SecQuery
from ..tools.research.market_indicators import indicator_notes, latest_indicators
from ..tools.research.market_rsi import describe_rsi, rsi_evidence
from .openui.program import tokens
from .openui.rendering import _explicit_rsi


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
    keys = (
        "filingId", "ticker", "reportDate", "formType", "sourceUrl", "itemCode", "type", "citationStatus",
        "conceptQName", "normalizedValue", "unit", "instantDate", "startDate", "endDate",
        "dimensions", "isNil", "conflict", "selectionReason", "evidenceUrl", "filingDate", "form",
    )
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
