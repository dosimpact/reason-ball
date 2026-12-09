"""Trusted, compact presentation inputs; the shared model owns OpenUI layout."""

import json
import re

from langchain_core.messages import AIMessage, HumanMessage


def presentation_input(state: dict, report_id: str | None = None) -> dict:
    report = state["analysis_result"]
    snapshot = report.get("chart_snapshot") or {}
    instances = [
        {key: item[key] for key in ("instanceId", "name", "parameters", "showSignal") if key in item}
        for item in snapshot.get("indicators", [])
        if isinstance(item, dict)
    ]
    if not instances:
        instances = [
            {"instanceId": item.get("instanceId") or f"indicator-{index}", "name": item["name"], "parameters": item["parameters"]}
            for index, item in enumerate(report["indicators"])
        ]
    indicators = [{key: item[key] for key in ("instanceId", "name", "parameters", "signal", "status", "error_message") if key in item} for item in report["indicators"]]
    answer = {key: report.get(key) for key in ("symbol", "interval", "requested_count", "currency", "source_url", "fetched_at", "warnings", "evidence")}
    answer.update({"period": {"start": report["dates"][0], "end": report["dates"][-1]}, "indicators": indicators})
    messages = state.get("messages", [])
    latest = next((index for index in range(len(messages) - 1, -1, -1) if isinstance(messages[index], HumanMessage)), -1)
    answer["explanation"] = "\n".join(str(message.content) for message in messages[latest + 1:] if isinstance(message, AIMessage) and not message.tool_calls and message.content)
    context = {
        "kind": "technical_analysis",
        "instructions": (
            "Compose this verified analysis freely using catalog components. Display source, period, "
            "currency, warnings and grounded explanation. Draw price and indicators with "
            'FinancialChartPlot(chart), where chart is a Query("technical_analysis_chart", ...). '
            "Never embed or invent OHLCV or indicator series arrays. Use schema_version=2 and the "
            "supplied instances JSON. Query fallback must have empty bars and indicators. Bind "
            "ticker, interval, count and instances to reactive variables and set chart Query refresh "
            'to 0. Define catalog = Query("technical_analysis_catalog", {}, null). Put the plot, '
            "Action([@Run(chart)]) and the ticker, interval and count controls in QueryPanel. Pass "
            "the same reactive instances binding used by the chart Query as its fourth argument and "
            "catalog as its fifth. Use Disclosure with Text, Caption, Table or Link for indicator "
            "summaries and provenance. Preserve the original analysis timestamp when query conditions change."
        ),
        "chartQuery": {"ticker": report["symbol"], "interval": report["interval"], "count": str(report["requested_count"]), "schema_version": 2, "instances": json.dumps(instances, ensure_ascii=False)},
        "chartFallback": {**{key: value for key, value in snapshot.items() if key not in {"bars", "indicators"}}, "schemaVersion": 2, "bars": [], "indicators": []},
    }
    if report_id:
        context["canvasItems"] = [{"id": report_id + ":chart", "declaration": "canvasChart", "title": report["symbol"] + " · 가격 차트", "instances": []}]
        for index, item in enumerate(indicators):
            instance = next((value for value in instances if item.get("instanceId") and value.get("instanceId") == item["instanceId"]), None)
            if instance is None:
                instance = instances[index]
            context["canvasItems"].append({"id": report_id + ":indicator:" + str(index), "declaration": f"canvasIndicator{index}", "title": report["symbol"] + " · " + item["name"] + " 차트", "instances": [instance]})
        context["instructions"] += (
            " For each canvasItems entry assign a QueryPanel to its exact declaration name and include "
            "that name exactly once as a direct child of root = Col([...]). Keep the chart controls and "
            "plot in that panel. Use independent reactive variables and chart Query per panel with its "
            "supplied instances subset. IDs and titles are application metadata; never put IDs into the DSL."
        )
    return {"question": str(messages[latest].content) if latest >= 0 else "", "answer": answer, "presentation_context": context, "host_evidence": False}


def _top_level_parts(source: str, separators: str) -> list[str]:
    depth = 0
    start = 0
    parts = []
    for index, char in enumerate(source):
        if char in "([{":
            depth += 1
        elif char in ")]}":
            depth -= 1
        elif depth == 0 and char in separators:
            parts.append(source[start:index].strip())
            start = index + 1
    return [part for part in [*parts, source[start:].strip()] if part]


def canvas_item_errors(program: str, required_declarations: set[str]) -> list[str]:
    """Check the model's placement of server-owned selection declarations."""
    masked = re.sub(
        r""""(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*' """,
        lambda match: " " * len(match[0]),
        program,
        flags=re.VERBOSE | re.DOTALL,
    )
    if re.search(r"\b(?:CanvasItem|CanvasGrid)\s*\(", masked):
        return ["Canvas boundaries are host-owned; use named QueryPanel declarations only."]

    assignments = {}
    for statement in _top_level_parts(masked, ";\n"):
        name, _, value = statement.partition("=")
        assignments.setdefault(name.strip(), []).append(value.strip())
    root = assignments.get("root", [])
    match = re.fullmatch(r"Col\s*\(([\s\S]*)\)", root[0]) if len(root) == 1 else None
    arguments = _top_level_parts(match[1], ",") if match else []
    children = arguments[0] if arguments else ""
    if not (children.startswith("[") and children.endswith("]")):
        return ["Use root = Col([...]) with selectable declarations as direct children."]

    direct_children = _top_level_parts(children[1:-1], ",")
    values_source = "\n".join(value for values in assignments.values() for value in values)
    errors = []
    for name in sorted(required_declarations):
        values = assignments.get(name, [])
        if len(values) != 1 or not re.match(r"QueryPanel\s*\(", values[0]):
            errors.append(f"Define exactly one {name} = QueryPanel(...).")
        references = re.findall(rf"(?<![.\w$@]){re.escape(name)}(?!\w|\s*:)", values_source)
        if direct_children.count(name) != 1 or len(references) != 1:
            errors.append(f"Use {name} exactly once as a direct child of root.")
    return errors
