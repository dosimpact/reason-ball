"""Render a calculated scenario through the standard, read-only Query connector."""

from domains.research_canvas.valuation import LABELS

from ..program import literal


def valuation_panel(name: str, payload: dict) -> list[str]:
    inputs = payload["inputs"]
    method = inputs["method"]
    query = f"{name}_valuationData"
    labels = dict(LABELS)
    if method in ("reverse_dcf", "fcff_dcf", "fcff_recovery"):
        labels["discount_pct"] = "WACC (%)"
    else:
        labels["discount_pct"] = "자기자본비용 (%)"
    reactive_fcff = method in ("fcff_dcf", "fcff_recovery")
    if reactive_fcff:
        labels["price"] = f"입력 비교 가격 ({inputs['currency']}/주)"
    if method == "fcff_recovery":
        labels["growth_pct"] = "매출 성장률 (%)"
    if method == "index_dcf":
        labels["payout_pct"] = "배당·순자사주 매입 지급률 (%)"
        labels["roe_pct"] = "장기 정상 ROE (%)"
    if method == "rim":
        labels["payout_pct"] = "배당 지급률 (%)"
        labels["terminal_growth_pct"] = "잔여이익 영구성장률 (%)"

    zero_residual = inputs.get("terminal_mode") == "zero"
    sensitivity_axis = "ROE" if zero_residual else "영구성장률"
    lines, fields, controls, applied = [], [], [], []
    for key, value in inputs.items():
        if zero_residual and key == "terminal_growth_pct":
            continue
        if key in labels:
            ref = f"${name}_{key}"
            lines.append(f"{ref} = {literal(value)}")
            controls.append(f'Input({ref},{literal(labels[key])},"number")')
            fields.append(f"{key}:{ref}")
            applied.append(f"{query}.appliedInputs.{key} == {ref}")
        else:
            fields.append(f"{key}:{literal(value)}")
    fallback = {"status": "loading", "table": [], "sensitivity": []}
    lines.append(f'{query} = Query("research_canvas_valuation",{{{",".join(fields)}}},{literal(fallback)})')
    units = "지수 포인트" if method == "index_dcf" else inputs["currency"] + " · 금액과 주식 수는 기본 단위"
    ready = [
        f"Title({query}.summary)",
        f'Table(["항목","값","단위"],{query}.table)',
        f'Caption("민감도 · " + {query}.unit + " · 할인율과 {sensitivity_axis} 변경")',
        f'Table(["할인율","{sensitivity_axis} −0.5%p","기준 {sensitivity_axis}","{sensitivity_axis} +0.5%p"],{query}.sensitivity)',
    ]
    if reactive_fcff:
        if "price" in inputs:
            ready.insert(1, f"Text({query}.comparison)")
        if method == "fcff_recovery":
            chart_label = "가정 FCF 마진"
            chart_format = "percent"
            headers = ["시점", f"가정 매출 ({inputs['currency']})", "가정 FCF 마진 (%)", f"FCFF 대용치 ({inputs['currency']})"]
        else:
            chart_label = "가정 FCFF"
            chart_format = "currency"
            headers = ["시점", f"가정 FCFF ({inputs['currency']})"]
        ready.extend([
            'Caption("현재 모형의 연도별 경로 · 기준 시점은 할인 대상에서 제외합니다.")',
            f'Chart("line",{query}.projectionChart,"시점",[{literal(chart_label)}],{literal(chart_format)},{literal(inputs["currency"])})',
            f'Table({literal(headers)},{query}.projectionTable)',
            f'Text({query}.monitor)',
            f'Caption({query}.limits)',
        ])
    prepared = f'Col([{",".join(ready)}])'
    if reactive_fcff:
        checks = " && ".join(f"({item})" for item in applied)
        prepared = f'({checks} ? {prepared} : Text("가정이 바뀌었습니다. 재계산하면 현재 입력의 결과가 표시됩니다."))'
    result = (
        f'{query}.status == "ready" ? {prepared} : '
        f'{query}.status == "loading" ? Text("가정과 결과를 확인하고 있습니다.") : '
        f'Text({query}.summary ? {query}.summary : {query}.error)'
    )
    guidance = ""
    if method == "ddm" and payload.get("status") == "invalid":
        guidance = ('Caption("초기 가정에서는 배당 현재가치가 수렴하지 않습니다. '
                    '자기자본비용을 영구성장률보다 높게 조정하세요. 일정 성장 가정은 두 성장률을 동일하게 설정하세요."),')
    lines.append(
        f'{name}_model = Col([Caption({literal("초기 입력 · " + payload["source"])}),'
        f'Caption({literal(units + " · 입력 변경 후 결과는 가상 시나리오입니다.")}),'
        f'{guidance}Grid([{",".join(controls)}],2,145,2),Button("재계산",Action([@Run({query})])),'
        f'{result},Caption({literal(payload["methodology"])})])'
    )
    return lines
