"""Build an interactive rate comparison from dated monthly index observations."""

from ..program import literal


def _rate(value):
    return f"{value:.2f}%" if isinstance(value, (int, float)) else "자료 없음"


def index_change_panel(name, payload, dataset="rows"):
    latest = payload["latest"]
    measure = f"${name}_measure"
    yoy = f'{measure} == "yoy"'
    options = [{"value": "yoy", "label": "YoY · 전년동월비"}, {"value": "mom", "label": "MoM · 전월비"}]
    initial = "mom" if dataset == "changes" or not payload["rows"] else "yoy"
    lines = [f"{measure} = {literal(initial)}"]
    cards = []
    for i, item in enumerate(latest):
        card = f"{name}_metric{i}"
        def selected(left, right):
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
    ids = [item["seriesId"] for item in latest]
    views = []
    for dataset in ("rows", "changes"):
        # Chart coerces missing cells to zero. Compare only dates with every requested value.
        rows = [
            {"date": row["date"], **{key: row[key] for key in ids}}
            for row in payload[dataset] if all(isinstance(row.get(key), (int, float)) for key in ids)
        ]
        ref = f"{name}_{dataset}"
        lines.append(f"{ref} = " + (
            f'Chart("line",{literal(rows)},"date",{literal(ids)},"percent")'
            if rows else 'Text("모든 지표의 변화율이 확인된 공통 월이 없습니다.")'
        ))
        views.append(ref)
    sources = " · ".join(f"[{s['id']}]({s['url']})" for s in payload["sources"] if s.get("url"))
    note = "카드는 지표별 최신 관측월, 차트는 변화율을 함께 계산할 수 있는 공통 월 기준입니다."
    if skipped := payload.get("errors"):
        note += " 조회하지 못한 지표: " + ", ".join(skipped) + "."
    lines.append(
        f'{name}_index_changes = Col([SegmentedControl({measure},{literal(options)}),'
        f'Grid([{",".join(cards)}],{min(4, len(cards))},145,2),Caption({literal(note)}),'
        f'Col([Title("월별 추이"),{yoy} ? {views[0]} : {views[1]}]),Markdown({literal(sources)})])'
    )
    return lines
