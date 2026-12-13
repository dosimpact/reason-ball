"""Assess the stakes of a management adjustment, without endorsing it."""

import re


def enrich(question, values, notes):
    cash, reported = values["표준 FCF"], values["제시 FCF"]
    gap = reported - cash
    sbc = values.get("주식보상")
    if cash > 0:
        notes.append(f"표준 대비 조정률 {100 * gap / cash:+.2f}% = 차이 / 표준 FCF.")
    else:
        notes.append("표준 FCF가 비양수여서 조정률로 개선 폭을 판단하지 않습니다.")
    if sbc is not None:
        notes.append(
            f"SBC 전액이 조정이라고 가정해도 잔차 {gap - sbc:g}억원 = {gap:g} − {sbc:g}. 간접법에서 이미 더한 주식보상을 다시 더하면 이중 계상입니다. 대안은 대체 현금보상 비용을 한 번 반영하거나 미래 희석 주식 수로 나누는 방식입니다. 두 비용을 중복 반영하지 마세요."
        )
    if not re.search(
        "영구|할인율|WACC|저평가|고평가|기업가치|시가총액|적정가|요구수익",
        question,
        re.I,
    ):
        return

    def single(pattern, unit):
        found = re.findall(
            rf"(?:{pattern})(?:은|는|을|를|이|가)?\s*[:=]?\s*([+-]?[\d,]+(?:\.\d+)?)\s*({unit})",
            question,
            re.I,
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
        and re.search("WACC|FCFF", question, re.I)
    ):
        ev = equity + debt
    if ev is not None and ev > 0 and re.search("WACC|FCFF", question, re.I):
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
