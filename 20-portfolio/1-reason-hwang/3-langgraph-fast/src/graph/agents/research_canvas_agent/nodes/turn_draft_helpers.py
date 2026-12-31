"""Pure draft normalization, query binding, and patch assembly helpers for Research Canvas."""

from __future__ import annotations

import json
import re
from uuid import uuid4

from pydantic import TypeAdapter, ValidationError

from domains.research_canvas.sec_alternative import ai_evidence_label
from domains.research_canvas.valuation import LABELS, ValuationRequest, value_scenario

from ..schemas import (
    Block,
    CanvasBlock,
    FredQuery,
    PriceQuery,
    Request,
    ResearchCanvasQuery,
    SecQuery,
)
from ..state import ResearchCanvasState
from .canvas_templates import STARTER_TEMPLATES, WORKBOOK_TEMPLATES, CanvasTemplateId
from .conversation import project_conversation
from .draft_document import draft_symbol, normalize_draft_ticker
from .openui.panels.market_programs import business_cycle, cycle_coverage
from .openui.panels.valuation_model import valuation_panel
from .openui.program import (
    NAME,
    append_children,
    argument_ranges,
    reachable_statements,
    statements,
)
from .openui.program import literal as _literal
from .openui.rich_text import RichTextDocument, editor_bindings
from .research_response import Record, StateValue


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
        return (
            f'{name} = Query("research_canvas_sec",{{ticker:{ticker_ref}{overview}}},'
            '{rows:[],annualFinancials:[],annualSegments:[],status:"loading"})'
        )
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
            if observation["payload"].get("mode") in ("edgar_request_graph", "edgar_local_graph"):
                local_index = observation["payload"]["mode"] == "edgar_local_graph"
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
        cells = [
            row["ticker"], f"{row['form']} · {row['filingDate']} · Item {row['itemCode']}",
            row["excerpt"], directions or "—",
        ]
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
