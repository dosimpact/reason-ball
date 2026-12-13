"""Trusted, compact presentation inputs; the shared model owns OpenUI layout."""

import json

from langchain_core.messages import AIMessage, HumanMessage


def presentation_input(state: dict) -> dict:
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
            'Button("데이터 새로고침",Action([@Run(chart)])) and the ticker, interval and count controls in a Col. '
            "Use IndicatorControls(instancesBinding,catalog) with the same reactive instances binding "
            "as the chart Query. Use Title, Caption, Table or Link for indicator "
            "summaries and provenance. Preserve the original analysis timestamp when query conditions change."
        ),
        "chartQuery": {"ticker": report["symbol"], "interval": report["interval"], "count": str(report["requested_count"]), "schema_version": 2, "instances": json.dumps(instances, ensure_ascii=False)},
        "chartFallback": {**{key: value for key, value in snapshot.items() if key not in {"bars", "indicators"}}, "schemaVersion": 2, "bars": [], "indicators": []},
    }
    return {"question": str(messages[latest].content) if latest >= 0 else "", "answer": answer, "presentation_context": context, "host_evidence": False}
