"""Render a verified monthly comparison through the Research Canvas query runtime."""

from domains.research_canvas.monthly_comparison import MonthlyComparisonRequest

from ..program import literal


def _table(data, fields, units):
    headers = []
    for field in fields:
        label = literal(field)
        unit = f"{units}[{label}]"
        headers.append(f'{unit} ? {label} + " (" + {unit} + ")" : {label}')
    cells = ",".join(f"record[{literal(field)}]" for field in fields)
    return f'Table([{",".join(headers)}],@Each({data},"record",[{cells}]))'


def _chart(plot, data, category, fields, unit):
    return (
        f"Chart({literal(plot)},{data},{literal(category)},{literal(fields)},"
        f'{unit} == "%" || {unit} == "Percent" ? "percent" : "number")'
    )


def _ranked_rows(data, panel, measure):
    key = literal(measure)
    if panel.rank_by_absolute:
        data = f'@Each({data},"entry",{{rank:@Abs(entry[{key}]),row:entry}})'
        key = '"rank"'
    sorted_rows = f"@Slice(@Sort({data},{key},{literal(panel.sort_direction)}),0,{panel.limit or 60})"
    return (
        f'@Each({sorted_rows},"entry",entry.row)'
        if panel.rank_by_absolute
        else sorted_rows
    )


def monthly_comparison_panel(name, observation, panel):
    request = MonthlyComparisonRequest.model_validate(observation["args"])
    payload = observation["payload"]
    query = f"{name}_monthlyData"
    content = f"{name}_monthly"
    dataset = payload[panel.dataset]
    fields = list(dict.fromkeys(key for record in dataset for key in record))
    category = panel.category if panel.category in fields else "date"
    values = list(
        dict.fromkeys(
            key for key in panel.value_fields if key in fields and key != category
        )
    )
    columns = [category, *values] if values else fields[:8]
    units = f"{query}.fieldUnits"
    data = f"{query}.{panel.dataset}"
    measure = values[0] if values else None
    ranking = (
        panel.plot == "ranking"
        and measure
        and all(isinstance(row.get(measure), (int, float)) for row in dataset)
    )
    if ranking:
        data = _ranked_rows(data, panel, measure)
    table = _table(data, columns, units)
    children = [
        f'Caption("관측 기준 " + {query}.asOf)',
        f"{query}.scopeNote ? Caption({query}.scopeNote) : null",
    ]
    numeric = [
        field
        for field in values
        if all(isinstance(row.get(field), (int, float)) for row in dataset)
    ]
    if ranking:
        children.append(
            _chart("bar", data, category, [measure], f"{units}[{literal(measure)}]")
        )
        children.append(table)
    elif panel.plot in ("line", "bar") and numeric:
        first_unit = f"{units}[{literal(numeric[0])}]"
        common = _chart(panel.plot, data, category, numeric, first_unit)
        if len(numeric) > 1 and panel.dataset == "rows":
            separate = []
            for field in numeric:
                unit = f"{units}[{literal(field)}]"
                separate.extend(
                    [
                        f'Caption({literal(field)} + " · " + {unit})',
                        _chart(panel.plot, data, category, [field], unit),
                    ]
                )
            same_unit = " && ".join(
                f"{first_unit} == {units}[{literal(field)}]" for field in numeric[1:]
            )
            children.append(f"{same_unit} ? {common} : Col([{','.join(separate)}])")
        else:
            children.append(common)
        children.append(f'Col([Title("관측값 표"),{table}])')
    else:
        children.append(table)

    links = f'Markdown(@Join(@Each({query}.sources,"item","[" + item.id + "](" + item.url + ")")," · "))'
    result = (
        f'{query}.status == "ready" ? Col([{",".join(children)}]) : '
        f'{query}.status == "loading" ? Text("월별 비교 자료를 불러오는 중입니다.") : '
        f'Text({query}.error ?? {query}.reason ?? "표시할 공통 관측월이 없습니다.")'
    )
    fallback = {"status": "loading", "rows": [], "changes": [], "sources": []}
    return [
        f'{query} = Query("research_canvas_fred_monthly_comparison",{literal(request.model_dump())},{literal(fallback)})',
        f"{content} = Col([Button(\"데이터 새로고침\",Action([@Run({query})])),{result},{links}])",
    ]
