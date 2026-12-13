"""Assess the stakes of a management adjustment, without endorsing it."""

import re


def sbc_hypotheses(gap, sbc, unit):
    if sbc is None or sbc < 0:
        return (
            "주식보상액 또는 부호가 확인되지 않아 조정 방향과 잔차를 추정하지 않습니다."
        )
    plus, minus = gap - sbc, gap + sbc
    return (
        f"조정 차이 {gap:+,.2f}{unit} · SBC를 가산했다면 잔차 {plus:g}{unit}, 경제적 비용으로 차감했다면 잔차 {minus:g}{unit}입니다. "
        "잔차가 0이어도 실제 조정표 없이는 원인을 단정할 수 없습니다. 간접법 영업현금에서 이미 더한 주식보상을 다시 더하면 이중 계상입니다. "
        "같은 보상비를 비용으로 차감하면서 동일한 미래 희석을 또 반영하지 않습니다."
    )


def recurrence_bridge(ocf, capex, target, unit):
    """Isolate each operating cash assumption required to reproduce adjusted FCF."""
    standard = ocf - capex
    change = target - standard
    needed_ocf = target + capex
    allowed_capex = ocf - target
    if change > 0:
        conclusion = (
            f"두 항목을 고정하면 FCF는 {standard:z,.2f}{unit}입니다. 조정 FCF를 영구화하려면 "
            f"일회성 지출의 미재발 등으로 차액 {change:z,.2f}{unit}만큼 반복 현금이 늘어나는지 검증해야 합니다."
        )
    elif change < 0:
        conclusion = (
            f"두 항목을 고정하면 FCF는 {standard:z,.2f}{unit}입니다. 더 낮은 조정 FCF를 적용하려면 "
            f"반복되는 현금 감소 또는 비용 {abs(change):,.2f}{unit}의 근거가 필요합니다."
        )
    else:
        conclusion = f"두 항목을 유지하면 표준 FCF와 조정 FCF가 {standard:z,.2f}{unit}로 일치합니다."
    paths = (
        f"현금 설비투자 고정 → 필요한 영업현금 {needed_ocf:z,.2f}{unit} "
        f"(현재 대비 {change:+z,.2f}{unit}). 영업현금 고정 → 설비투자 한도 {allowed_capex:z,.2f}{unit} "
        f"(현재 대비 {-change:+z,.2f}{unit})."
    )
    if allowed_capex < 0:
        paths += " 음수 설비투자는 불가능해 영업현금 고정만으로는 목표에 도달할 수 없습니다."
    table = {
        "조정 FCF 달성 · 설비투자 고정 시 필요한 영업현금": needed_ocf,
        "조정 FCF 달성 · 고정 설비투자에서 영업현금 증감": change,
        "조정 FCF 달성 · 영업현금 고정 시 설비투자 한도": allowed_capex,
        "조정 FCF 달성 · 고정 영업현금에서 설비투자 증감": -change,
    }
    return conclusion, paths, table


def enrich(question, values, notes):
    cash, reported = values["표준 FCF"], values["제시 FCF"]
    gap = reported - cash
    sbc = values.get("주식보상")
    if cash > 0:
        notes.append(f"표준 대비 조정률 {100 * gap / cash:+.2f}% = 차이 / 표준 FCF.")
    else:
        notes.append("표준 FCF가 비양수여서 조정률로 개선 폭을 판단하지 않습니다.")
    notes.append(sbc_hypotheses(gap, sbc, "억원"))
    valuation_requested = re.search(
        "영구|할인율|WACC|저평가|고평가|기업가치|시가총액|적정가|요구수익",
        question, re.IGNORECASE,
    )
    recurrence_requested = re.search(
        r"반복|고정|필요.{0,9}(?:영업현금|설비투자)|유지.{0,9}(?:영업현금|설비투자)",
        question, re.IGNORECASE,
    )
    if "영업현금" in values and "설비투자" in values:
        conclusion, paths, rows = recurrence_bridge(
            values["영업현금"], values["설비투자"], reported, "억원"
        )
        if recurrence_requested or valuation_requested:
            notes[:0] = [conclusion, paths]
            values.update({label: f"{amount:z,.2f}" for label, amount in rows.items()})
        elif gap:
            notes.append(paths)
    if not valuation_requested:
        return

    if values.get("매출", 0) > 0:
        notes.append(
            f"경영진 조정 FCF 마진 {100 * reported / values['매출']:.2f}% · 표준 대비 {100 * gap / values['매출']:+.2f}%p."
        )
    notes.append(
        "조정액 전액의 영구 할인은 안전하다고 볼 수 없습니다. 일회성 지출이라면 지급명세와 재발 여부를, 성장투자라면 유지 투자와의 구분 및 후속 매출·현금 회수를 확인하세요. 유지비라면 차감해야 하며 성장투자를 빼면서 성장 효과만 남기면 과대평가됩니다."
    )
    notes.append(
        "판단 전환에는 공시 조정표에서 차이 전액을 설명하고 다음 실적에서도 같은 기준의 반복 현금이 가격 요구액을 넘는 증거가 필요합니다. 현재 시총 또는 주가와 희석 주식 수, 순부채가 없으면 주당 저평가 판단은 보류합니다."
    )

    def single(pattern, unit):
        found = re.findall(
            rf"(?:{pattern})(?:은|는|을|를|이|가)?\s*[:=]?\s*([+-]?[\d,]+(?:\.\d+)?)\s*({unit})",
            question,
            re.IGNORECASE,
        )
        if len(found) == 1:
            n, u = found[0]
            return float(n.replace(",", "")) * {
                "조원": 1e4,
                "만원": 1e-4,
                "원": 1e-8,
            }.get(u, 1)
        return None

    r = single(r"할인율|WACC|요구수익률|자기자본비용|r\b", r"%(?!p)")
    g = single(r"영구\s*성장률?|성장률|g\b", r"%(?!p)")
    if g is None and re.search(
        "무성장|성장 없이|매년 동일|영구.{0,8}(?:유지|고정)|영구히 같은", question
    ):
        g = 0
    if r is None or g is None or not -100 < g < r or r <= 0:
        notes.insert(
            0,
            "영구가치·저평가 판정 보류 · 지속 가능한 연간 현금과 양의 할인율, 그보다 낮은 영구성장률을 명시해야 합니다.",
        )
        return
    if min(cash, reported) <= 0:
        notes.insert(
            0,
            "비양수 현금흐름을 영구화해 적정가를 정하지 않습니다. 정상화 경로와 재투자 근거가 필요합니다.",
        )
        return
    forward = bool(re.search("차기|차년도|다음 해|내년|1년차", question))
    k = (100 if forward else 100 + g) / (r - g)
    notes.append(
        f"조건부 연말 영구가치 · {'다음 해' if forward else '현재 연간'} 현금 기준, r {r:g}%, g {g:g}%. 표준 {cash * k:,.2f}억원 / 조정 {reported * k:,.2f}억원, 차이 {gap * k:,.2f}억원. 조정액의 반복성과 성장에 필요한 재투자가 확인돼야 차이를 인정할 수 있습니다."
    )
    values.update(
        {
            "표준 영구가치(가정)": f"{cash * k:.2f}",
            "조정 영구가치(가정)": f"{reported * k:.2f}",
        }
    )
    unit = "조원|억원|만원|원"
    ev = single(r"현재 기업가치|시장 기업가치|EV\b", unit)
    equity = single("시가총액|시총", unit)
    debt = single("순부채|순차입금", unit)
    netcash = single("순현금", unit)
    if debt is None and netcash is not None:
        debt = -netcash
    if (
        ev is None
        and equity is not None
        and debt is not None
        and re.search("WACC|FCFF", question, re.IGNORECASE)
    ):
        ev = equity + debt
    if ev is not None and ev > 0 and re.search("WACC|FCFF", question, re.IGNORECASE):
        hurdle = ev / k
        decision = lambda x: (
            "저평가" if x > hurdle else "고평가" if x < hurdle else "동률"
        )
        notes.insert(
            0,
            f"FCFF 대용 가정에서 시장 EV {ev:g}억원의 손익분기 현금은 {hurdle:.2f}억원입니다. 표준 기준 {decision(cash)}, 조정 기준 {decision(reported)}입니다. 다음 실적에서 지속 가능한 연간 FCFF가 이 기준을 넘는지로 재판단합니다.",
        )
    else:
        notes.insert(
            0,
            "저평가 판단 보류 · 영구가치만으로 매수 근거가 되지 않습니다. FCFF와 WACC에는 비교할 시장 EV(시총 + 순부채), 주주 현금에는 자기자본비용과 시총이 필요합니다.",
        )
