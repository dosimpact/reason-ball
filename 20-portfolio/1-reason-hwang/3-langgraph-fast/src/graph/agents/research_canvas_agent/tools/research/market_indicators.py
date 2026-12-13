"""Compact, dated readings derived from the chart arrays, never from a second quote."""

import math


def latest_indicators(snapshot: dict) -> list[dict]:
    bars = snapshot.get("bars", [])
    if not bars:
        return []
    readings = []
    for item in snapshot.get("indicators", []):
        values = {}
        for line in item.get("series", []):
            points = line.get("values", [])
            latest = points[-1] if len(points) == len(bars) and item.get("status") == "success" else None
            key = line.get("role") or line.get("key")
            if key:
                values[key] = (
                    round(latest, 4)
                    if isinstance(latest, (int, float)) and not isinstance(latest, bool) and math.isfinite(latest)
                    else None
                )
        readings.append({
            "name": item["name"], "parameters": item.get("parameters", {}),
            "asOf": bars[-1]["time"], "values": values,
        })
    return readings


def indicator_notes(chart: dict, answer: str = "") -> list[str]:
    """Supply missing chart endpoints when the agent only acknowledges the edit."""
    notes = []
    for item in chart.get("indicators", []):
        if item["name"] == "BBANDS":
            labels = {"upper": "상단", "middle": "중심", "lower": "하단"}
            label = "볼린저 밴드"
        elif item["name"] == "ATR":
            labels = {"atr": "변동폭"}
            label = "ATR"
        else:
            continue
        period = item["parameters"].get("timeperiod")
        if period:
            label += f"({period})"
        title = f"{chart['ticker']} · {item['asOf']} · {label}"
        values = item["values"]
        if any(values.get(key) is None for key in labels):
            notes.append(f"{title}의 마지막 완료 봉에서 유효값을 확인할 수 없습니다.")
            continue
        if answer and all(
            any(format(values[key], spec) in answer for spec in (".2f", ",.2f", "g", ""))
            for key in labels
        ):
            continue
        detail = ", ".join(f"{name} {values[key]:,.2f}" for key, name in labels.items())
        notes.append(f"{title} · {detail} {chart.get('currency') or ''}".rstrip())
    return notes
