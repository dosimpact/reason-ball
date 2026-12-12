"""Draw directional relationships that the selected source actually describes."""

from ..program import literal


def relationship_panel(payload, panel):
    origin = panel.category
    destination = panel.value_fields[0] if panel.value_fields else None
    if not origin or not destination or origin == destination:
        return None
    rows = payload.get(panel.dataset, [])
    if not rows or not all(isinstance(row.get(k), str) and row[k].strip()
                           for row in rows for k in (origin, destination)):
        return None
    links = {s["id"]: s["url"] for s in payload.get("sources", []) if s.get("url", "").startswith("https://")}
    cards = []
    for row in rows[:panel.limit]:
        parts = [f'Row([Badge({literal(row[origin])}),Text("→"),Badge({literal(row[destination])})],1,"center","start",true)']
        for field in panel.value_fields[1:]:
            if field not in (origin, destination, "reference") and row.get(field):
                parts.append(f"Text({literal(str(row[field]))})")
        ref = row.get("reference")
        if ref in links:
            parts.append(f"Markdown({literal(f'[{ref}]({links[ref]})')})")
        cards.append(f'Card([{",".join(parts)}],"soft")')
    if payload.get("scopeNote"):
        cards.append(f"Caption({literal(payload['scopeNote'])})")
    return "Col([" + ",".join(cards) + "])"
