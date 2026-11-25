"""Compose an editable monthly assessment from planner-selected criteria."""

from datetime import date

from .program import literal


def monthly_checklist(name: str, criteria: list[str], data: str | None) -> list[str]:
    history, month = f"${name}_history", f"${name}_month"
    choices = [f"${name}_choice{i}" for i in range(len(criteria))]
    lines = [f"{history} = []"]
    if data:
        lines.extend([
            f'{month} = "최신월"',
            f'{name}_months = @Take({data}.rows,-24)',
            f'{name}_selected = {month} == "최신월" ? @Last({name}_months).date : {month}',
        ])
        options = f'@Concat(["최신월"],@Each({name}_months,"m",m.date))'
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
    record = f"{{month:{name}_selected,{fields}}}"
    update = f'@Append(@Filter({history},"month","!=",{name}_selected),{record})'
    lines.append(f"{name}_ready = {ready} ? true : false")
    children.append(f'Button("평가 저장",Action([@Set({history},{update})]),"default","primary","sm",null,{name}_ready == false)')
    columns = literal(["관측월", *criteria])
    cells = ",".join(["m.month", *(f"m.v{i}" for i in range(len(criteria)))])
    children.append(f'Table({columns},@Each(@Sort({history},"month"),"m",[{cells}]))')
    lines.append(f"{name}_checklist = Col([{','.join(children)}])")
    return lines
