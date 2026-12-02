"""Translate a planner's field selections to a dated, read-only observation panel."""

from math import isfinite

from ..program import literal

_TREEMAP_MAX_ITEMS = 80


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
            "evidenceKind": payload.get("evidenceKind"),
            "additiveFields": payload.get("additiveFields", {}),
            "rankingBasis": payload.get("rankingBasis"),
            "contributionFields": payload.get("contributionFields", {}),
            "fieldUnits": payload.get("fieldUnits", {}),
            "fields": {
                name: list(dict.fromkeys(key for row in records for key in row if isinstance(row, dict)))
                for name in ("rows", "changes", "horizons", "gross", "weeklyChanges", "windowChanges", "balanceExtremes")
                if (records := payload.get(name)) and isinstance(records[0], dict)
            },
        }
    return catalog


def _number(value):
    return type(value) in (int, float) and isfinite(value)


def _category(value):
    return _number(value) or isinstance(value, str) and bool(value.strip())


def _table(columns, rows, extras=None):
    cells = [
        [row.get(key) if _category(row.get(key)) else None for key in columns]
        + ([extras[index]] if extras is not None else [])
        for index, row in enumerate(rows)
    ]
    headers = [*columns, "전체 대비 비중"] if extras is not None else columns
    return f"Table({literal(headers)},{literal(cells)})"


def _chart(plot, rows, category, values, unit=None):
    data = [{key: row[key] for key in [category, *values]} for row in rows]
    arguments = [plot, data, category, values]
    if unit == "%":
        arguments.append("percent")
    elif unit == "USD":
        arguments.extend(("currency", unit))
    return "Chart(" + ",".join(map(literal, arguments)) + ")"


def _ranking(rows, category, value, columns, panel, unit):
    eligible = [
        row for row in rows
        if _category(row.get(category)) and _number(row.get(value))
    ]
    if not eligible:
        return ['Text("순위를 계산할 수치가 없습니다.")', _table(columns, rows)]
    ranked = sorted(eligible, key=lambda row: abs(row[value]) if panel.rank_by_absolute else row[value], reverse=panel.sort_direction == "desc")
    selected = ranked[:panel.limit]
    note = f"{len(ranked)}개 관측값 중 {len(selected)}개 표시"
    if len(ranked) < len(rows):
        note += f" · 순위를 산출할 수 없는 {len(rows) - len(ranked)}개 제외"
    table = _table(columns, selected)
    return [
        f"Caption({literal(note)})",
        _chart("bar", selected, category, [value], unit),
        table,
    ]


def _composition(rows, category, value, columns, panel, additive_fields):
    labels = [str(row.get(category)) for row in rows]
    valid = value in additive_fields and len(set(labels)) == len(rows) and all(
        _category(row.get(category)) and _number(row.get(value)) and row[value] >= 0
        for row in rows
    )
    total = sum(row[value] for row in rows) if valid else 0
    if not _number(total) or total <= 0:
        return ['Text("전체 대비 비중을 계산할 수 없습니다.")', _table(columns, rows)]
    ranked = sorted(rows, key=lambda row: row[value], reverse=True)
    limit = min(panel.limit or len(ranked), len(ranked))
    if len(ranked) > _TREEMAP_MAX_ITEMS:
        limit = min(limit, _TREEMAP_MAX_ITEMS - 1)
    selected = ranked[:limit]
    remainder = ranked[limit:]
    shares = [row[value] / total * 100 for row in selected]
    tiles = [
        {"label": str(row[category]), "value": share}
        for row, share in zip(selected, shares)
    ]
    subtotal = sum(row[value] for row in selected)
    note = f"전체 {len(rows)}개 합계 {total:,}"
    if remainder:
        others = sum(row[value] for row in remainder)
        tiles.append({"label": f"나머지 {len(remainder)}개 합계", "value": others / total * 100})
        note += f" · 상위 {limit}개 합계 비중 {subtotal / total:.2%}"
    details = []
    if panel.show_item_details:
        for row, share in zip(selected[:20], shares[:20]):
            table = _table(columns, [row], [f"{share:.2f}%"])
            details.append(f'Disclosure({literal(str(row[category]))},[{table}])')
        if remainder:
            details.append(f'Disclosure("나머지 종목",[{_table(columns, remainder, [f"{row[value] / total:.2%}" for row in remainder])}])')
    return [
        f"Caption({literal(note)})",
        f"Treemap({literal(panel.title)},{literal(tiles)},\"%\")",
        _table(columns, selected, [f"{share:.2f}%" for share in shares]),
        *details,
    ]


def observation_panel(observations, panel, *, extended_charts=False):
    observation = observations.get(panel.observation_id)
    if not observation:
        return 'Text("요청한 조사 자료를 확인할 수 없습니다.")'
    payload = observation["payload"]
    rows = payload.get(panel.dataset) or []
    fields = list(dict.fromkeys(
        key for row in rows for key, value in row.items() if _category(value)
    ))
    if not fields:
        return 'Text("표시할 관측값이 없습니다.")'
    x = panel.category if panel.category in fields else fields[0]
    values = list(dict.fromkeys(key for key in panel.value_fields if key in fields and key != x))
    columns = [x, *values] if values else fields[:8]
    sources = payload.get("sources", [])
    source = ", ".join(item["id"] for item in sources if item.get("id")) or payload.get("source")
    observed_at = payload.get("asOf") or payload.get("periodEnd")
    value = panel.value_fields[0] if panel.value_fields else None
    if panel.plot in ("ranking", "composition") and value in fields and not any(_number(row.get(value)) for row in rows):
        measure = (payload.get("rankingBasis") or {}).get("measure")
        numeric_choices = [key for key in values if any(_number(row.get(key)) for row in rows)]
        value = measure if measure in numeric_choices else next(iter(numeric_choices), value)
    unit = payload.get("fieldUnits", {}).get(value) or payload.get("unit")
    kind = "선별한 공개 참고자료" if payload.get("evidenceKind") == "curated_reference" else "생성 시점 관측값"
    caption = " · ".join(filter(None, (kind, source, observed_at, unit)))
    children = [f"Caption({literal(caption)})"]
    if (filed := payload.get("filed")):
        children.append(f"Caption({literal(f'공시 접수일 {filed}')})")
    if (note := payload.get("scopeNote")):
        children.append(f"Caption({literal(note)})")
    if (unavailable := payload.get("unavailableYears")):
        years = ", ".join(map(str, unavailable))
        children.append(f"Caption({literal(f'관측값이 없는 연도 {years}')})")
    if panel.plot in ("ranking", "composition") and (panel.category != x or value not in values):
        children.extend(['Text("비교할 항목과 수치를 지정해야 합니다.")', _table(columns, rows)])
    elif panel.plot == "contribution" and panel.dataset in payload.get("contributionFields", {}):
        spec = payload["contributionFields"][panel.dataset]
        components, total = spec["components"], spec["total"]
        keys = [*components, total]
        if extended_charts:
            args = ["bar", rows, x, keys, "number", None, True, 270, [total], False]
            children.append("Chart(" + ",".join(map(literal, args)) + ")")
        else:
            children.extend([_chart("bar", rows, x, components), _chart("line", rows, x, [total])])
        children.append(f'Disclosure("기여도 관측값",[{_table([x, *keys], rows)}])')
    elif panel.plot == "ranking":
        children.extend(_ranking(rows, x, value, columns, panel, unit))
    elif panel.plot == "composition":
        children.extend(_composition(
            rows, x, value, columns, panel, payload.get("additiveFields", {}).get(panel.dataset, [])
        ))
    else:
        table = _table(columns, rows)
        numeric = [key for key in values if all(_number(row.get(key)) for row in rows)]
        units = {payload.get("fieldUnits", {}).get(field, payload.get("unit")) for field in numeric}
        if len(units) > 1 and panel.plot in ("line", "bar"):
            for field in numeric:
                field_unit = payload.get("fieldUnits", {}).get(field) or payload.get("unit")
                children.append(f"Caption({literal(field + (' · ' + field_unit if field_unit else ''))})")
                children.append(_chart(panel.plot, rows, x, [field], field_unit))
            children.append(f'Disclosure("관측값 표",[{table}])')
        elif numeric and panel.plot in ("line", "bar") and all(_category(row.get(x)) for row in rows):
            children.append(_chart(panel.plot, rows, x, numeric))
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
