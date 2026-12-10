"""Render compatible observed datasets with one selection shared across their views."""

from math import isfinite

from domains.research_canvas.positioning import CATEGORIES, MARKETS

from ..program import literal


def _number(value):
    return type(value) is int or (type(value) is float and isfinite(value))


def _cell(value):
    return isinstance(value, str) or _number(value)


def _columns(payload, dataset, fields, *, chart=False):
    rows = payload.get(dataset)
    if not isinstance(rows, list) or not rows:
        return None
    if not all(
        isinstance(row, dict)
        and _cell(row.get(fields[0]))
        and all((_number if chart else _cell)(row.get(field)) for field in fields[1:])
        for row in rows
    ):
        return None
    return [{field: row[field] for field in fields} for row in rows]


def _source_links(payload):
    links = [
        f"[{item['id']}]({item['url']})"
        for item in payload.get("sources") or []
        if item.get("id") and str(item.get("url", "")).startswith("https://")
    ]
    source_url = payload.get("sourceUrl") or payload.get("source")
    if not links and isinstance(source_url, str) and source_url.startswith("https://"):
        links.append(f"[자료 원문]({source_url})")
    return " · ".join(links)


def _variant_label(observation_id, observation):
    arguments = " · ".join(
        str(value) for value in (observation.get("args") or {}).values()
        if _cell(value)
    )
    title = observation["payload"].get("title") or ""
    if title and arguments and title != arguments:
        return f"{title} · {arguments}"
    return title or arguments or observation_id


def _comparison_variants(observations, panel):
    ids = list(dict.fromkeys(panel.observation_ids))
    fields = list(dict.fromkeys([panel.category, *panel.value_fields]))
    change_fields = list(dict.fromkeys([panel.change_category, *panel.change_fields]))
    has_changes = bool(panel.change_category or panel.change_fields)
    if (
        len(ids) < 2
        or not panel.category
        or len(fields) < 2
        or (has_changes and (not panel.change_category or len(change_fields) < 2))
    ):
        return {}

    variants = {}
    dimensions = set()
    for index, observation_id in enumerate(ids):
        observation = observations.get(observation_id)
        if not observation:
            return {}
        payload = observation["payload"]
        if payload.get("status") not in (None, "ready"):
            return {}
        unit = payload.get("unit")
        dimensions.add((observation["tool"], unit))
        rows = _columns(payload, panel.dataset, fields, chart=panel.plot != "table")
        changes = (
            _columns(payload, "changes", change_fields, chart=panel.change_plot != "table")
            if has_changes else None
        )
        if rows is None or (has_changes and changes is None):
            return {}
        as_of = payload.get("asOf") or payload.get("periodEnd")
        variants[f"option{index + 1}"] = {
            "label": _variant_label(observation_id, observation),
            "caption": " · ".join(filter(None, (
                "생성 시점 관측값", payload.get("source"), as_of, unit,
            ))),
            "rows": rows,
            "table": [list(row.values()) for row in rows] if panel.plot == "table" else [],
            "changeRows": changes or [],
            "changes": [list(row.values()) for row in changes] if changes else [],
            "links": _source_links(payload),
        }

    labels = [variant["label"] for variant in variants.values()]
    if len(set(labels)) != len(labels):
        for observation_id, variant in zip(ids, variants.values(), strict=True):
            if labels.count(variant["label"]) > 1:
                variant["label"] += f" ({observation_id})"
    return variants if len(dimensions) == 1 else {}


def comparison_available(observations, panel):
    return bool(_comparison_variants(observations, panel))


def merge_comparison_panels(panels, observations):
    """Combine complementary row and change views over the same observations."""
    paired = {}
    omitted = set()
    for index, rows in enumerate(panels):
        if rows.type != "comparison" or rows.dataset != "rows" or index in omitted or index in paired:
            continue
        for change_index, changes in enumerate(panels):
            if (
                change_index in omitted
                or change_index in paired
                or changes.type != "comparison"
                or changes.dataset != "changes"
                or set(changes.observation_ids) != set(rows.observation_ids)
                or changes.plot not in ("line", "bar", "table")
            ):
                continue
            categories = {field for field in (rows.change_category, changes.change_category, changes.category) if field}
            if len(categories) != 1:
                continue
            merged = rows.model_copy(update={
                "change_category": changes.category,
                "change_fields": list(dict.fromkeys([*rows.change_fields, *changes.value_fields, *changes.change_fields])),
                "change_plot": changes.plot,
            })
            if comparison_available(observations, merged):
                paired[min(index, change_index)] = merged
                omitted.add(max(index, change_index))
                break
    return [paired.get(index, panel) for index, panel in enumerate(panels) if index not in omitted]


def _chart(plot, data, category, fields):
    return f"Chart({literal(plot)},{data},{literal(category)},{literal(fields)})"


def _query_table(data, fields):
    cells = ",".join(f"record[{literal(field)}]" for field in fields)
    return f'Table({literal(fields)},@Each({data},"record",[{cells}]))'


def _position_metals(observations, panel):
    metals = []
    for observation_id in dict.fromkeys(panel.observation_ids):
        observation = observations[observation_id]
        metal = (observation.get("args") or {}).get("metal")
        if observation["tool"] != "futures_positioning" or metal not in MARKETS:
            return []
        metals.append(metal)
    return metals if len(metals) == len(set(metals)) else []


def _live_positions(name, panel, metals, options, links):
    selection = f"${name}_selection"
    query = f"{name}_positions"
    data = f"{query}.{panel.dataset}"
    fields = list(dict.fromkeys([panel.category, *panel.value_fields]))
    children = [
        f'Caption({query}.source + " · " + {query}.asOf + " · contracts")',
        'Caption("순포지션 = 롱 계약 − 숏 계약 · 단위 계약")',
        _query_table(data, fields) if panel.plot == "table"
        else _chart(panel.plot, data, panel.category, fields[1:]),
    ]
    if panel.change_fields:
        fields = list(dict.fromkeys([panel.change_category, *panel.change_fields]))
        children.append('Caption("전주 대비 변화")')
        if panel.change_plot != "table":
            children.append(_chart(panel.change_plot, f"{query}.changes", panel.change_category, fields[1:]))
        children.append(_query_table(f"{query}.changes", fields))
    children.append(
        f'Col([Title("주별 증감과 롱·숏 원계약"),Table(["보고일",{",".join(literal(k) for k in CATEGORIES)}],'
        f'@Each({query}.weeklyChanges,"r",[r.date,{",".join("r[" + literal(k) + "]" for k in CATEGORIES)}])),'
        f'Table(["보고일","참여자","롱","숏","순포지션"],@Each({query}.gross,"r",[r.date,r.category,r.long,r.short,r.net]))])'
    )
    if links:
        # The connector returns current observations. Provider links remain tied to their instrument.
        children.append(f'Markdown({literal(links)}[{selection}])')
    result = (
        f'{query}.error ? Text({query}.error) : '
        f'{query}.asOf ? Col([{",".join(children)}]) : Text("CFTC 데이터를 불러오는 중입니다.")'
    )
    choices = [{**option, "value": metal} for metal, option in zip(metals, options, strict=True)]
    return [
        f"{selection} = {literal(metals[0])}",
        f'{query} = Query("research_canvas_positions",{{metal:{selection}}},{{rows:[],changes:[]}})',
        (
            f'{name}_comparison = Col([Select({selection},{literal(choices)},"비교 대상"),'
            f'Col([Button("데이터 새로고침",Action([@Run({query})])),{result}])])'
        ),
    ]


def switchable_observation(name, observations, panel):
    variants = _comparison_variants(observations, panel)
    content = f"{name}_comparison"
    if not variants:
        return [f'{content} = Text("함께 비교할 관측값을 확인할 수 없습니다.")']

    selection = f"${name}_selection"
    data = f"{name}_variants"
    active = f"{name}_active"
    options = [{"value": key, "label": variant["label"]} for key, variant in variants.items()]
    metals = _position_metals(observations, panel)
    if metals:
        links = {
            metal: variant["links"]
            for metal, variant in zip(metals, variants.values(), strict=True)
        }
        return _live_positions(name, panel, metals, options, links if any(links.values()) else {})

    fields = list(dict.fromkeys([panel.category, *panel.value_fields]))
    children = [
        f'Select({selection},{literal(options)},"비교 대상")',
        f"Caption({active}.caption)",
    ]
    if panel.plot == "table":
        children.append(f"Table({literal(fields)},{active}.table)")
    else:
        children.append(
            _chart(panel.plot, f"{active}.rows", panel.category, fields[1:])
        )
    if panel.change_fields:
        change_fields = list(dict.fromkeys([panel.change_category, *panel.change_fields]))
        children.append('Caption("변화")')
        if panel.change_plot != "table":
            children.append(
                _chart(panel.change_plot, f"{active}.changeRows", panel.change_category, change_fields[1:])
            )
        children.append(f"Table({literal(change_fields)},{active}.changes)")
    if any(variant["links"] for variant in variants.values()):
        children.append(f"Markdown({active}.links)")
    return [
        f"{selection} = {literal(next(iter(variants)))}",
        f"{data} = {literal(variants)}",
        f"{active} = {data}[{selection}]",
        f"{content} = Col([{','.join(children)}])",
    ]
