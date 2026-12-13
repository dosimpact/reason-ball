"""Build an editable introduction and linked annual series from full tool observations."""

from uuid import uuid4

from ..program import append_children, literal
from ..rich_text import rich_text_block
from .sec_fiscal_views import _source, _table


def introduction_patch(observations):
    overview = observations["basic_overview"]["payload"]
    name = "issuer_" + uuid4().hex[:10]
    binding, editor = rich_text_block(name, overview["title"], overview["body"])
    lines = [binding, f"{name} = {editor}"]
    blocks = [{"statement": name, "title": overview["title"]}]
    annual = observations.get("years", {}).get("payload", {})
    rows = annual.get("rows", [])
    if rows:
        unit = annual["unit"]
        fields = {"revenueBillions": "매출", "operatingIncomeBillions": "영업이익"}
        chart_fields = [
            label
            for key, label in fields.items()
            if all(row.get(key) is not None for row in rows)
        ]
        data = [
            {
                "periodEnd": r["periodEnd"],
                **{
                    label: r[key]
                    for key, label in fields.items()
                    if label in chart_fields
                },
            }
            for r in rows
        ]
        title = f"연간 연결 실적 · {unit} 십억"
        chart = name + "_chart"
        lines.append(
            f'{chart} = Card([Title({literal(title)}),Chart("bar",{literal(data)},"periodEnd",{literal(chart_fields)},"number")])'
        )
        blocks.append({"statement": chart, "title": title})
        headers = [
            "회계연도 말",
            "제출일",
            f"매출 (십억 {unit})",
            f"영업이익 (십억 {unit})",
            "영업이익률 (%)",
        ]
        values = [
            [
                r["periodEnd"],
                r.get("filed"),
                r["revenueBillions"],
                r.get("operatingIncomeBillions"),
                r.get("operatingMarginPct"),
            ]
            for r in rows
        ]
        table = _table(headers, values, [_source(r) for r in rows])
        label = f"확인된 {len(rows)}개 회계연도와 원문"
        lines.append(f"{name}_years = Card([Title({literal(label)}),{table}])")
        blocks.append({"statement": name + "_years", "title": label})
    root = append_children({}, [b["statement"] for b in blocks])
    return {"type": "patch", "program": "\n".join([root, *lines]), "blocks": blocks}
