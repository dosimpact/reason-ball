"""Render a verified derived-series or Z-score observation with live query refresh."""

from domains.research_canvas.derived_series import DerivedSeriesRequest

from ..program import literal


def _table(data, fields, units):
    headers = []
    for field in fields:
        label = literal(field)
        unit = f"{units}[{label}]"
        headers.append(f'{unit} ? {label} + " (" + {unit} + ")" : {label}')
    cells = ",".join(f"record[{literal(field)}]" for field in fields)
    return f'Table([{",".join(headers)}],@Each({data},"record",[{cells}]))'


def _series_chart(data, category, field, ref_lines):
    key = literal(field)
    label = "Z-score (σ)" if field == "zScore" else field
    points = (
        f'@Each({data},"r",'
        f'r[{key}] == null ? {{time:r[{literal(category)}]}} : {{time:r[{literal(category)}],value:r[{key}]}})'
    )
    series = (
        f'{{id:{key},title:{literal(label)},type:"line",color:"chart1",'
        f'priceScaleId:"right",data:{points},priceLines:{literal(ref_lines)}}}'
    )
    return f"FinancialSeriesChart({{height:280,series:[{series}]}})"


def _ordinary_chart(plot, data, category, fields, unit):
    focus = "true" if plot == "line" else "false"
    return (
        f"Chart({literal(plot)},{data},{literal(category)},{literal(fields)},"
        f'{unit} == "%" || {unit} == "Percent" ? "percent" : "number","",false,260,[],{focus})'
    )


def derived_series_panel(name, observation, panel):
    request = DerivedSeriesRequest.model_validate(observation["args"])
    payload = observation["payload"]
    query = f"{name}_derivedData"
    content = f"{name}_derived"
    dataset = payload[panel.dataset]
    fields = list(dict.fromkeys(key for record in dataset for key in record))
    category = panel.category if panel.category in fields else "date"
    values = list(
        dict.fromkeys(
            key for key in panel.value_fields if key in fields and key != category
        )
    )
    if not values and panel.plot in ("line", "bar"):
        defaults = [
            key
            for key in payload.get("defaultPlotFields", ["value"])
            if key in fields and key != category
        ]
        values = defaults or ([key for key in fields if key != category][:1])

    table_fields = []
    for candidate in ("period" if "period" in fields else category, *values):
        if candidate not in table_fields and candidate in fields:
            table_fields.append(candidate)
    if not values:
        table_fields = fields[:8]
    else:
        for extra in ("value", "zScore", "numeratorValue", "denominatorValue"):
            if extra in fields and extra not in table_fields and len(table_fields) < 6:
                table_fields.append(extra)

    units = f"{query}.fieldUnits"
    data = f"{query}.{panel.dataset}"
    ref_lines_map = payload.get("referenceLines") or {}
    children = [
        f'Caption("관측 기준 " + {query}.asOf)',
        f"{query}.scopeNote ? Caption({query}.scopeNote) : null",
    ]
    numeric = [
        field
        for field in values
        if any(isinstance(row.get(field), (int, float)) for row in dataset)
        and all(row.get(field) is None or isinstance(row.get(field), (int, float)) for row in dataset)
    ]

    if panel.plot in ("line", "bar") and numeric:
        if len(numeric) == 1 and numeric[0] in ref_lines_map and panel.plot == "line":
            children.append(_series_chart(data, category, numeric[0], ref_lines_map[numeric[0]]))
        elif "zScore" in numeric and "zScore" in ref_lines_map and panel.plot == "line":
            children.append(_series_chart(data, category, "zScore", ref_lines_map["zScore"]))
            others = [field for field in numeric if field != "zScore"]
            if others:
                children.append(
                    _ordinary_chart(panel.plot, data, category, others, f"{units}[{literal(others[0])}]")
                )
        elif (
            numeric == ["value"]
            and "trend" in fields
            and panel.plot == "line"
            and any(isinstance(row.get("trend"), (int, float)) for row in dataset)
        ):
            children.append(
                _ordinary_chart(panel.plot, data, category, ["value", "trend"], f'{units}["value"]')
            )
        else:
            children.append(
                _ordinary_chart(panel.plot, data, category, numeric, f"{units}[{literal(numeric[0])}]")
            )
        children.append(f'Col([Title("관측값 표"),{_table(data, table_fields, units)}])')
    else:
        children.append(_table(data, table_fields, units))

    links = f'Markdown(@Join(@Each({query}.sources,"item","[" + item.id + "](" + item.url + ")")," · "))'
    result = (
        f'{query}.status == "ready" ? Col([{",".join(children)}]) : '
        f'{query}.status == "loading" ? Text("파생 시계열 자료를 불러오는 중입니다.") : '
        f'Text({query}.error ?? {query}.reason ?? "표시할 공통 관측 기간이 없습니다.")'
    )
    fallback = {"status": "loading", "rows": [], "sources": [], "fieldUnits": {}}
    return [
        f'{query} = Query("research_canvas_derived_series",{literal(request.model_dump(exclude_none=True))},{literal(fallback)})',
        f'{content} = Col([Button("데이터 새로고침",Action([@Run({query})])),{result},{links}])',
    ]
