"""Build an interactive rate comparison from dated monthly index observations."""

from ..program import literal


def _rate(value):
    return f"{value:.2f}%" if isinstance(value, (int, float)) else "자료 없음"


def _common_ranges(rows, ids):
    intervals = []
    for index, row in enumerate(rows):
        if all(row[key] is not None for key in ids):
            if not intervals or intervals[-1][1] != index - 1:
                intervals.append([index, index])
            else:
                intervals[-1][1] = index
    return (
        ", ".join(
            rows[a]["date"] if a == b else f"{rows[a]['date']}~{rows[b]['date']}"
            for a, b in intervals
        )
        or "없음"
    )


def index_change_panel(name, payload, dataset="rows"):
    latest = payload["latest"]
    measure = f"${name}_measure"
    yoy = f'{measure} == "yoy"'
    options = [
        {"value": "yoy", "label": "YoY · 전년동월비"},
        {"value": "mom", "label": "MoM · 전월비"},
    ]
    initial = "mom" if dataset == "changes" or not payload["rows"] else "yoy"
    lines = [f"{measure} = {literal(initial)}"]
    cards = []
    for i, item in enumerate(latest):
        card = f"{name}_metric{i}"

        def selected(left, right, item=item):
            return f"{yoy} ? {literal(_rate(item.get(left)))} : {literal(_rate(item.get(right)))}"

        value = selected("yearOverYear", "monthOverMonth")
        previous = selected("previousYearOverYear", "previousMonthOverMonth")
        previous_month = (item.get("previousDate") or "")[:7]
        label = "직전 월 " + previous_month + " · "
        observed = f"관측월 {(item.get('date') or '미확인')[:7]} · {item['seriesId']}"
        lines.append(
            f'{card} = Card([Caption({literal(item["title"])}),Title({value},"lg"),'
            f'Caption({literal(label)} + ({previous})),Caption({literal(observed)})],"soft")'
        )
        cards.append(card)
    ids = list(
        dict.fromkeys(
            [s["id"] for s in payload["sources"]]
            + [item["seriesId"] for item in latest]
        )
    )
    months = payload.get("calendarMonths") or sorted(
        {r["date"] for dataset in ("rows", "changes") for r in payload[dataset]}
    )
    expanded = f"${name}_showTable"
    lines.append(f"{expanded} = false")
    views = []
    for dataset_key, mode in (("rows", "전년동월비"), ("changes", "전월비")):
        points = {r["date"]: r for r in payload[dataset_key]}
        rows = [
            {"date": m, **{key: points.get(m, {}).get(key) for key in ids}}
            for m in months
        ]
        values = [
            [r["date"], *[_rate(r[key]) if r[key] is not None else "—" for key in ids]]
            for r in rows
        ]
        ref = f"{name}_{dataset_key}"
        headers = ["월", *ids]
        lines.append(
            f'{ref}_plot = Chart("line",{literal(rows)},"date",{literal(ids)},"percent")'
        )
        lines.append(f"{ref}_table = Table({literal(headers)},{literal(values)})")
        common = f"{mode} · 전체 계열 공통 비교 기간 {_common_ranges(rows, ids)}"
        lines.append(
            f"{ref} = Col([Caption({literal(common)}),{ref}_plot,{expanded} ? {ref}_table : null])"
        )
        views.append(ref)
    sources = " · ".join(
        f"[{s['id']}]({s['url']})" for s in payload["sources"] if s.get("url")
    )
    note = "카드는 지표별 최신 관측월 기준입니다. 공표 시차나 관측 공백으로 해당 월 또는 비교 월의 지수가 없으면 —로 표시하고 선을 끊습니다. 전월비는 직전 달 대비 비연율입니다."
    if skipped := payload.get("errors"):
        note += " 조회하지 못한 지표: " + ", ".join(skipped) + "."
    window = f"{months[0]}~{months[-1]} · {len(months)}개월" if months else "월별 추이"
    lines.append(
        f"{name}_index_changes = Col([SegmentedControl({measure},{literal(options)}),"
        f"Grid([{','.join(cards)}],{min(4, len(cards))},145,2),Caption({literal(note)}),"
        f'Title({literal(window)}),Checkbox({expanded},"월별 표 펼치기 · {len(months)}행"),'
        f"{yoy} ? {views[0]} : {views[1]},Markdown({literal(sources)})])"
    )
    return lines
