"""Translate a planner's field selections to a dated, read-only observation panel."""

from .program import literal


def observation_catalog(observations: dict) -> dict:
    catalog = {}
    for key, observation in observations.items():
        payload = observation["payload"]
        catalog[key] = {
            "tool": observation["tool"],
            "arguments": observation["args"],
            "title": payload.get("title"),
            "unit": payload.get("unit"),
            "asOf": payload.get("asOf") or payload.get("periodEnd"),
            "fields": {
                name: list(records[0])
                for name in ("rows", "changes")
                if (records := payload.get(name)) and isinstance(records[0], dict)
            },
        }
    return catalog


def observation_panel(observations, panel):
    observation = observations.get(panel.observation_id)
    if not observation:
        return 'Text("요청한 조사 자료를 확인할 수 없습니다.")'
    payload = observation["payload"]
    rows = payload.get(panel.dataset) or []
    fields = list(dict.fromkeys(
        key for row in rows for key, value in row.items()
        if isinstance(value, (int, float, str))
    ))
    if not fields:
        return 'Text("표시할 관측값이 없습니다.")'
    x = panel.category if panel.category in fields else fields[0]
    values = [key for key in panel.value_fields if key in fields and key != x]
    columns = [x, *values] if values else fields[:8]
    cells = [[row.get(key) for key in columns] for row in rows]
    table = f"Table({literal(columns)},{literal(cells)})"
    sources = payload.get("sources", [])
    source = payload.get("source") or ", ".join(item["id"] for item in sources if item.get("id"))
    observed_at = payload.get("asOf") or payload.get("periodEnd")
    caption = " · ".join(filter(None, ("생성 시점 관측값", source, observed_at, payload.get("unit"))))
    children = [f"Caption({literal(caption)})"]
    numeric = [key for key in values if all(type(row.get(key)) in (int, float) for row in rows)]
    if numeric and panel.plot in ("line", "bar"):
        data = [{k: row.get(k) for k in [x, *numeric]} for row in rows]
        children.append(f"Chart({literal(panel.plot)},{literal(data)},{literal(x)},{literal(numeric)})")
        children.append(f'Disclosure("관측값 표",[{table}])')
    else:
        children.append(table)
    links = [
        f"[{item['id']}]({item['url']})"
        for item in sources
        if item.get("id") and str(item.get("url", "")).startswith("https://")
    ]
    source_url = payload.get("sourceUrl") or payload.get("source")
    if isinstance(source_url, str) and source_url.startswith("https://") and not links:
        links.append(f"[자료 원문]({source_url})")
    if links:
        children.append(f"Markdown({literal(' · '.join(links))})")
    return "Col([" + ",".join(children) + "])"
