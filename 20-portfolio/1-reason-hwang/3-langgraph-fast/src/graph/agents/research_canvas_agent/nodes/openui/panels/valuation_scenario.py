"""Reactive earnings-multiple scenarios using explicit user assumptions."""

from ..program import literal


def _baseline(panel):
    return (panel.ticker, (panel.scenario_currency or "").upper(), panel.baseline_eps, panel.baseline_multiple)


def combine_scenarios(panels):
    """The sensitivity table already includes a complete editable calculator."""
    combined, positions = [], {}
    for panel in panels:
        if (panel.type != "earnings_scenario" or panel.scenario_view not in {"calculator", "sensitivity"}
                or panel.baseline_eps is None or panel.baseline_multiple is None):
            combined.append(panel)
            continue
        key = _baseline(panel)
        if key not in positions:
            positions[key] = len(combined)
            combined.append(panel)
            continue
        index = positions[key]
        previous = combined[index]
        if panel.scenario_view == "sensitivity":
            multiples = list(dict.fromkeys([*previous.scenario_multiples, *panel.scenario_multiples]))
            if previous.scenario_view == "sensitivity" and (
                previous.sensitivity_pct != panel.sensitivity_pct or len(multiples) > 8
            ):
                combined.append(panel)
            else:
                combined[index] = panel.model_copy(update={"scenario_multiples": multiples[:8]})
    return combined


def scenario_title(panel):
    if panel.scenario_view == "sensitivity":
        return f"가상 적정 주가 민감도 · 기준 EPS ±{panel.sensitivity_pct:g}%"
    if panel.scenario_view == "waterfall":
        return "가상 적정 주가 변화 · EPS와 목표 PER 기여"
    if panel.scenario_view == "scenarios":
        return "가상 적정 주가 · 보수와 낙관 시나리오"
    return "가상 적정 주가 계산기 · EPS × 목표 PER"


def scenario_view(name, panel, bindings=None, declarations=None):
    owner = name
    if bindings is not None and panel.baseline_eps is not None and panel.baseline_multiple is not None:
        # A model may split matching panels across separate create operations in one edit batch.
        previous = bindings.get(_baseline(panel))
        if previous and all(f"${previous}_{key}" in (declarations or {}) for key in ("eps", "multiple")):
            owner = previous
        else:
            bindings[_baseline(panel)] = name
    eps, multiple = f"${owner}_eps", f"${owner}_multiple"
    next_eps, next_multiple = f"${name}_nextEps", f"${name}_nextMultiple"
    currency = panel.scenario_currency or "통화/주"
    lines, children = (
        [],
        [
            'Caption("사용자 가정 · 주당순이익 × 목표 PER · " + '
            + literal(currency)
            + ")"
        ],
    )

    def control(ref, value, label):
        if owner == name or ref not in (eps, multiple):
            lines.append(f"{ref} = {literal(value if value is not None else '')}")
        children.append(f'Input({ref},{literal(label)},"number")')

    control(eps, panel.baseline_eps, "기준 EPS")
    control(multiple, panel.baseline_multiple, "목표 PER (배)")
    ready = f'{eps} != "" && {multiple} > 0'
    children.append(
        f'{ready} ? Title("기준 평가액 " + @Round({eps} * {multiple},2) + " " + {literal(currency)}) : Caption("계산에 사용할 EPS와 양수 배수를 입력하세요.")'
    )
    if panel.scenario_view == "waterfall":
        control(next_eps, panel.alternate_eps, "변경 EPS")
        control(next_multiple, panel.alternate_multiple, "변경 목표 PER (배)")
        children.append(
            f'{ready} && {next_eps} != "" && {next_multiple} > 0 ? '
            f'WaterfallChart("가정별 평가액 변화",{eps} * {multiple},'
            f'[{{label:"EPS 변화",value:({next_eps} - {eps}) * {multiple}}},'
            f'{{label:"배수 변화",value:{next_eps} * ({next_multiple} - {multiple})}}],{literal(currency)}) : Caption("변경 가정을 입력하세요.")'
        )
    if panel.scenario_view == "scenarios":
        for suffix, label, eps_value, multiple_value in (
            ("bear", "보수", panel.alternate_eps, panel.alternate_multiple),
            ("bull", "낙관", panel.optimistic_eps, panel.optimistic_multiple),
        ):
            scenario_eps, scenario_multiple = f"${name}_{suffix}Eps", f"${name}_{suffix}Multiple"
            control(scenario_eps, eps_value, label + " EPS")
            control(scenario_multiple, multiple_value, label + " PER (배)")
            eps_effect = f"(({scenario_eps} - {eps}) * {multiple})"
            multiple_effect = f"({scenario_eps} * ({scenario_multiple} - {multiple}))"
            enabled = f'{ready} && {scenario_eps} != "" && {scenario_multiple} > 0'
            children.append(f'{enabled} ? Table(["시나리오","평가액","EPS 변화 기여","배수 변화 기여"],'
                            f'[[{literal(label)},@Round({scenario_eps} * {scenario_multiple},2),'
                            f'@Round({eps_effect},2),@Round({multiple_effect},2)]]) : Caption("{label} 가정을 입력하세요.")')
    if panel.scenario_view == "sensitivity":
        multiples = panel.scenario_multiples
        rows = []
        for sign in (-1, 0, 1):
            factor = 1 + sign * panel.sensitivity_pct / 100
            label = f"{sign * panel.sensitivity_pct:+g}%" if sign else "기준 EPS"
            cells = [literal(label), *(f"@Round({eps} * {factor} * {m},2)" for m in multiples)]
            rows.append(f'@Append([{",".join(cells)}],@Round({eps} * {factor} * {multiple},2))')
        headers = literal(["EPS 가정", *(f"{m:g}배" for m in multiples)])
        children.append(
            f'{ready} ? Table(@Append({headers},"입력 PER " + {multiple} + "배"),[{",".join(rows)}]) : null'
        )
    lines.append(f"{name}_scenario = Col([{','.join(children)}])")
    return lines


def implied_eps_view(name, price, filing, multiple):
    bars = price.get("bars") or []
    currency = price.get("currency")
    if not bars or not currency or not bars[-1].get("close"):
        return [
            f'{name}_implied = Text("통화와 완료 종가를 확인할 수 없어 요구 EPS를 계산할 수 없습니다.")'
        ]
    close, day = bars[-1]["close"], bars[-1]["time"]
    ref = f"${name}_targetMultiple"
    children = [
        f"Caption({literal(f'{day} 완료 종가 {close:,.2f} {currency} · 요구 EPS = 종가 ÷ 목표 PER')})",
        f'Input({ref},"목표 PER (배)","number")',
        f'{ref} > 0 ? Title("요구 EPS " + @Round({close} / {ref},2) + {literal(" " + currency + "/주")}) : Caption("양수 배수를 입력하세요.")',
    ]
    quarters = sorted(
        (
            r
            for r in filing.get("rows", [])
            if r.get("metric") == "dilutedEps"
            and r.get("periodEnd", "") <= day
            and (r.get("filed") or "") <= day
        ),
        key=lambda r: r.get("periodEnd", ""),
        reverse=True,
    )
    if quarters:
        q = quarters[0]
        children.append(
            f"Caption({literal('최근 공시 희석 EPS · ' + str(q.get('periodEnd')) + ' · ' + str(q.get('value')) + ' ' + str(q.get('unit') or ''))})"
        )
    else:
        children.append('Caption("비교할 최근 공시 EPS를 확인하지 못했습니다.")')
    return [
        f"{ref} = {literal(multiple if multiple is not None else '')}",
        f"{name}_implied = Col([{','.join(children)}])",
    ]


def eps_coverage(price, filing):
    """Show actual quarters around the latest reported fiscal period, including an annual filing."""
    day = price.get("as_of")
    if not day or not filing.get("rows"):
        return ""
    quarters = [
        r
        for r in filing["rows"]
        if r.get("metric") == "dilutedEps"
        and r.get("unit") == "USD/shares"
        and r.get("filed", "9999") <= day
        and r.get("periodEnd")
    ]
    periods = [
        r["periodEnd"]
        for r in filing.get("annualFinancials", [])
        if r.get("periodEnd") and r["periodEnd"] <= day
    ]
    periods.extend(r["periodEnd"] for r in quarters)
    if not periods:
        return ""
    end = max(periods)
    year, month = map(int, end[:7].split("-"))
    last = year * 12 + month - 1
    rows = []
    for target in range(last - 9, last + 1, 3):
        label = f"{target // 12:04}-{target % 12 + 1:02}"
        q = next((r for r in quarters if r["periodEnd"].startswith(label)), None)
        rows.append(
            f"| {q['periodEnd'] if q else label + ' 예상 종료월'} | {q['value'] if q else '미확보'} |"
        )
    return (
        "\n\n최근 공시에서 확인한 회계기간을 기준으로 정렬했습니다.\n\n| 분기 종료 | 희석 EPS (USD/주) |\n|---|---:|\n"
        + "\n".join(rows)
    )
