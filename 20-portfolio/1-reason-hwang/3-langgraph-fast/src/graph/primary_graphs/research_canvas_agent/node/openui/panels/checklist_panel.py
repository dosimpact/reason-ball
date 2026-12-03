"""Compose an editable monthly assessment from planner-selected criteria."""

from datetime import date

from ..program import literal


def monthly_checklist(name: str, criteria: list[str], data: str | None, *, normalized_cli: bool = False) -> list[str]:
    history, month = f"${name}_history", f"${name}_month"
    choices = [f"${name}_choice{i}" for i in range(len(criteria))]
    lines = [f"{history} = []"]
    if data:
        current_month = date.today().replace(day=1).isoformat()
        lines.extend([
            f'{month} = "최신월"',
            f'{name}_months = @Take({data}.rows,-{12 if normalized_cli else 24})',
            f'{name}_selected = {month} == "최신월" ? @Last({name}_months).date : {month}',
        ])
        lines.append(f'{name}_observedDates = @Each({name}_months,"m",m.date)')
        options = (f'@Last({name}_months).date == {literal(current_month)} ? '
                   f'@Concat(["최신월"],{name}_observedDates) : '
                   f'@Concat(["최신월",{literal(current_month)}],{name}_observedDates)')
    else:
        today = date.today()
        end = today.year * 12 + today.month - 1
        dates = [f"{i // 12:04d}-{i % 12 + 1:02d}" for i in range(end - 23, end + 1)]
        lines.extend([f"{month} = {literal(dates[-1])}", f"{name}_selected = {month}"])
        options = literal(dates)

    children = [f'Select({month},{options},"관측월")']
    for choice, criterion in zip(choices, criteria, strict=True):
        lines.append(f'{choice} = "미입력"')
        children.append(f'Select({choice},["미입력","개선","유지","악화"],{literal(criterion)})')
    ready = " && ".join([f"{name}_selected", *(f'{choice} != "미입력"' for choice in choices)])
    fields = ",".join(f"v{i}:{choice}" for i, choice in enumerate(choices))
    score = " + ".join(f'({choice} == "개선" ? 1 : 0)' for choice in choices)
    lines.append(f"{name}_score = {score}")
    observed = ""
    if data:
        lines.append(f'{name}_value = @Find({name}_months,"date",{name}_selected)')
        observed = f",observation:({name}_value ? {name}_value.value : null)"
        children.append(f'Caption("평가 대상월 " + {name}_selected + " · " + ({name}_value ? "발표 관측값 " + {name}_value.value : "관측값 미발표"))')
    record = f"{{month:{name}_selected,{fields},score:{name}_score{observed}}}"
    update = f'@Append(@Filter({history},"month","!=",{name}_selected),{record})'
    lines.append(f"{name}_ready = {ready} ? true : false")
    children.append(f'Button("평가 저장",Action([@Set({history},{update})]),"default","primary","sm",null,{name}_ready == false)')
    headers = ["관측월", *criteria, "개선 항목 수"]
    fields = ["m.month", *(f"m.v{i}" for i in range(len(criteria))), "m.score"]
    if data:
        headers.extend(["저장 당시 관측값", "같은 달의 현재 관측값"])
        fields.extend(["m.observation", f'@Find({data}.rows,"date",m.month).value'])
        lines.extend([
            f'{name}_trend = {{id:"observed",type:"line",title:"관측 지표",data:@Each({name}_months,"m",{{time:m.date,value:m.value}})}}',
            f'{name}_votes = {{id:"assessment",type:"histogram",priceScaleId:"left",title:"사용자 평가 · 개선 항목 수",data:@Each(@Sort({history},"month"),"m",{{time:m.month,value:m.score}})}}',
        ])
        benchmark = ""
        if normalized_cli:
            lines.extend([
                f'{name}_baseline = {{id:"baseline",type:"line",title:"장기 추세 100",data:@Each({name}_months,"m",{{time:m.date,value:100}})}}',
                f'{name}_latest = @Last({name}_months)',
                f'{name}_previous = @First(@Take({name}_months,-2))',
                f'{name}_monthlyChange = {name}_latest.value - {name}_previous.value',
            ])
            phase = f'{name}_latest.value >= 100 ? ({name}_monthlyChange >= 0 ? "확장" : "둔화") : ({name}_monthlyChange >= 0 ? "회복" : "위축")'
            children.append(
                f'Caption(@Count({name}_months) >= 2 ? "최신 관측월 " + {name}_latest.date + '
                f'" · 지수 " + @Round({name}_latest.value, 3) + " · 전월 대비 " + '
                f'@Round({name}_monthlyChange, 3) + "점 · 국면 " + ({phase}) : '
                '"국면 판정에 두 관측월이 필요합니다.")'
            )
            benchmark = f",{name}_baseline"
        children.append(f'FinancialSeriesChart({{series:@Count({history}) > 0 ? [{name}_trend{benchmark},{name}_votes] : [{name}_trend{benchmark}]}})')
    columns = literal(headers)
    cells = ",".join(fields)
    children.append(f'Table({columns},@Each(@Sort({history},"month"),"m",[{cells}]))')
    lines.append(f"{name}_checklist = Col([{','.join(children)}])")
    return lines
