"""Compare an explicitly labeled pair and solve fixed-input reversal conditions."""

import re

from domains.research_canvas.hypothesis import (
    HypothesisInputs,
    assess_inputs,
    cash_test_notes,
)

from .hypothetical_thesis import _parse_case

_NAME = r"(?:[A-Za-z][A-Za-z0-9.\-]{0,14}|[가-힣]{1,14}?)"
_STAT = (
    r"매출|영업|현금|OCF|CFO|FCF|설비투자|CapEx|운전\s*자본|"
    r"평균|기말|기초|순이익|ROE|금액\s*단위|"
    r"전년|직전|현재|최근|올해|작년|TTM|(?:19|20)\d{2}년"
)
_ENTITY = re.compile(
    rf"(?<!\w)(?:(?:회사|기업)\s*(?P<prefix>{_NAME})(?:은|는|의)?\s*[:：]?|"
    rf"(?P<suffix>{_NAME})\s*(?:회사|기업|사)(?:은|는|가|의)?\s*[:：]?|"
    rf"(?P<label>{_NAME})(?:은|는|의|[:：])|(?P<short>[A-Za-z])(?=\s))"
    rf"\s*[:：]?\s*(?={_STAT})",
    re.IGNORECASE,
)
_NOT_ENTITY = {
    "가상",
    "가정",
    "발표",
    "제시",
    "보고",
    "조정",
    "공시",
    "경영진",
    "예시",
    "예제",
    "모두",
    "전년",
    "올해",
    "현금",
    "두",
    "각",
    "공통",
    "각각",
    "년",
    "회사",
    "기업",
    "매출",
    "단위",
    "비교",
    "자료",
    "금액",
    "기준",
    "경우",
    "다음",
    "설명",
    "수치",
    "두회사",
    "두기업",
    "입력",
    "질문",
    "아래",
    "이",
    "ocf",
    "fcf",
    "capex",
    "cfo",
    "roe",
    "영업현금",
    "영업현금흐름",
    "작년",
    "운전자본",
    "투자",
    "순이익",
}


def _entries(question):
    return [
        (m, name)
        for m in _ENTITY.finditer(question)
        if (name := next(label for label in m.groups() if label)).lower()
        not in _NOT_ENTITY
    ]


def multiple_subjects(question):
    return len({name for _, name in _entries(question)}) > 1 or bool(
        re.search(
            r"(?:두|2)\s*(?:기업|회사|업체|곳|종목|법인)|(?:기업|회사)\s*(?:두|2)\s*(?:곳|개)|양사|두\s*사(?:의|가|를)",
            question,
        )
    )


def _groups(question):
    if not re.search(
        r"가상|hypothetical|(?:비교)?\s*가정\s*[:：]|예제", question, re.IGNORECASE
    ):
        return None
    entries = _entries(question)
    if not entries:
        return None
    prefix = question[: entries[0][0].start()]
    sections: dict[str, list[str]] = {}
    for idx, (match, name) in enumerate(entries):
        end = entries[idx + 1][0].start() if idx + 1 < len(entries) else len(question)
        sections.setdefault(name, []).append(question[match.end() : end])
    if len(sections) != 2:
        return None
    return [(name, prefix + " " + " ".join(parts)) for name, parts in sections.items()]


def _display(value):
    return "미산출" if value is None else f"{value:z,.4f}".rstrip("0").rstrip(".")


def _rate(value):
    return f"{value:z.2f}%"


def _crossing(marks, symbol, params, metric, denominator, numerator, unit):
    names = tuple(marks)
    high, low = sorted(names, key=lambda name: marks[name], reverse=True)
    a, b = marks[high], marks[low]
    where = f"{symbol} · " if symbol else ""
    gap = a - b
    if gap < 1e-10:
        return [
            f"{where}두 회사의 {metric}은 {_rate(a)}로 동일합니다. 한 쪽만 개선되면 순위가 바뀝니다."
        ]
    base, value = params[low]
    if base <= 0:
        return [
            f"{where}{metric} {high} 우위 · 격차 {gap:.4f}%p. 분모가 양수인 역산 기준이 부족합니다."
        ]
    needed = base * a / 100
    movement = needed - value
    return [
        (
            f"{where}{metric} {high} 우위 · {gap:.4f}%p. {denominator} 기준을 고정하면 {low}의 {numerator} 동률 기준은 "
            f"{_display(needed)} {unit[low]}이며 현재보다 {_display(movement)} {unit[low]} 늘려야 합니다. "
            "이를 초과해야 우열이 뒤집힙니다."
        )
    ]


def _cash_break_even(margins, cases, basis):
    lead, trail = sorted(margins, key=lambda name: margins[name], reverse=True)
    if abs(margins[lead] - margins[trail]) < 1e-10:
        return []
    trailing = cases[trail]
    p = trailing.current
    assumed_adjustment = (
        p.working_capital_ocf_effect
        if basis == "wc_excluded"
        else p.recurring_ocf_adjustment
        if basis == "recurring"
        else 0
    )
    assert (
        p.revenue is not None
        and p.ocf is not None
        and p.capex is not None
        and assumed_adjustment is not None
    )
    unit = trailing.amount_unit
    target_fcf = p.revenue * margins[lead] / 100
    required_cfo = p.capex + target_fcf
    allowed_capex = p.ocf - assumed_adjustment - target_fcf
    cfo_name = {
        "wc_excluded": "운전자본 제외 영업현금",
        "recurring": "일회성 제외 영업현금",
    }.get(basis, "영업현금")
    notes = [
        (
            f"{trail}의 매출·현금 설비투자를 고정할 때 {cfo_name}의 동률 기준은 {_display(required_cfo)} {unit}입니다. "
            f"현 수준보다 {_display(required_cfo - (p.ocf - assumed_adjustment))} {unit} 늘려야 동률이고, 이를 초과하면 우위로 바뀝니다."
        )
    ]
    if allowed_capex >= 0:
        notes.append(
            f"{trail}의 매출·{cfo_name}을 고정하면 현금 설비투자를 {_display(allowed_capex)} {unit}까지 "
            f"{_display(p.capex - allowed_capex)} {unit} 줄여야 동률입니다. 이보다 낮아야 우위로 바뀝니다."
        )
    else:
        notes.append(
            f"{trail}의 현 조건에서는 현금 설비투자를 0으로 줄여도 동률에 이르지 못합니다."
        )
    notes.append(
        "한 변수만 바꾼 동률 기준입니다. 설비투자 감축이 미래 영업현금에 주는 영향, 매출 변화 및 일회성 반전을 포함하지 않습니다."
    )
    return notes


def _row(rows, label, first, second, detail, unit="%"):
    rows.append([label, _display(first), _display(second), unit, detail, []])


def _rank_text(margins):
    if any(value is None for value in margins.values()):
        return "미판정"
    first, second = margins
    if abs(margins[first] - margins[second]) < 1e-10:
        return "동률"
    return f"{max(margins, key=margins.get)} 우위"


def _cash_headline(cases, estimates, mismatched, has_wc):
    if mismatched:
        return "같은 기간의 수치가 아니므로 회사 간 현금 우위와 설비투자 효과의 비교를 보류합니다."
    standard = {name: item["fcf_margin"] for name, item in estimates.items()}
    adjusted = {name: item["wc_excluded_margin"] for name, item in estimates.items()}
    condition = (
        ""
        if all(case.current.label for case in cases.values())
        else "기간·범위가 같다면 "
    )
    findings = f"{condition}보고 영업현금 기준 표준 FCF 마진은 {_rank_text(standard)}"
    if has_wc:
        findings += f", 운전자본 제외 마진은 {_rank_text(adjusted)}"
    return (
        findings
        + "이며 투자 확대가 본업 악화를 일으켰는지는 이 수치만으로 판정할 수 없습니다."
    )


def _signed(value):
    if value is None:
        return "미산출"
    if value == 0:
        return "0"
    return f"{value:+z,.4f}".rstrip("0").rstrip(".")


def _cash_chat_table(cases, calculations, own_history):
    def fcf(old, new, key, margin):
        r = lambda value: "미산출" if value is None else _rate(value)
        return f"{_display(old[key])} ({r(old[margin])}) → {_display(new[key])} ({r(new[margin])})"

    def comparable_value(name, key):
        report, history = calculations[name], own_history[name]
        old, new = report["prior"], report["current"]
        if key == "standard":
            return fcf(old, new, "fcf", "fcf_margin")
        if key == "wc":
            return fcf(old, new, "wc_excluded_fcf", "wc_excluded_margin")
        if key == "bridge":
            if "standard_fcf_delta" not in history:
                return "미산출"
            return (
                f"{_signed(history['ocf_delta'])} − ({_signed(history['capex_delta'])})"
                f" = {_signed(history['standard_fcf_delta'])}"
            )
        if key == "wc_bridge":
            if "wc_excluded_fcf_delta" not in history:
                return "미산출"
            return (
                f"{_signed(history['ocf_delta'])} − ({_signed(history['wc_delta'])}) "
                f"− ({_signed(history['capex_delta'])}) = {_signed(history['wc_excluded_fcf_delta'])}"
            )
        return "미산출"

    labels = {
        "standard": "표준 FCF · 마진",
        "wc": "운전자본 제외 FCF · 마진",
        "bridge": "ΔOCF − Δ설비투자 = Δ표준 FCF",
        "wc_bridge": "ΔOCF − Δ운전자본 효과 − Δ설비투자 = Δ제외 FCF",
    }
    return "\n".join(
        [
            "| 이전 → 현재 | "
            + " | ".join(
                f"{name} ({case.amount_unit})".replace("|", r"\|")
                for name, case in cases.items()
            )
            + " |",
            "| --- | ---: | ---: |",
            *[
                "| "
                + label
                + " | "
                + " | ".join(comparable_value(name, key) for name in cases)
                + " |"
                for key, label in labels.items()
            ],
        ]
    )


def _structural_working_capital(cases, estimates):
    margins = {name: report["wc_excluded_margin"] for name, report in estimates.items()}
    if any(value is None for value in margins.values()):
        return []
    winner, runner = sorted(margins, key=margins.__getitem__, reverse=True)
    gap = margins[winner] - margins[runner]
    if gap < 1e-10:
        return []
    a, b = cases[winner].current, cases[runner].current
    assert (
        a.revenue
        and b.revenue
        and a.working_capital_ocf_effect is not None
        and b.working_capital_ocf_effect is not None
    )
    wc_a = 100 * a.working_capital_ocf_effect / a.revenue
    wc_b = 100 * b.working_capital_ocf_effect / b.revenue
    observed = wc_a - wc_b
    threshold = wc_b - gap
    need = threshold * a.revenue / 100
    delta = need - a.working_capital_ocf_effect
    return [
        (
            f"운전자본이 반복된다면 · {winner}의 성장에 현금이 계속 묶이고 {runner}의 유입이 구조적이라면 "
            "운전자본을 뺀 마진 우위를 지속 가능한 현금 우위로 해석하기 어렵습니다. "
            f"제외 마진 격차는 {winner} 기준 {_signed(gap)}%p, 실제 운전자본률 격차는 "
            f"{_signed(observed)}%p({_signed(wc_a)}% − ({_signed(wc_b)}%))입니다. "
            f"매출·운전자본 제외 영업현금·설비투자를 고정하면 운전자본률 격차가 {_signed(-gap)}%p일 때 표준 마진 동률, "
            f"그보다 낮으면 {runner}, 높으면 {winner}가 앞섭니다."
        ),
        (
            f"일시 효과라면 · {runner}의 운전자본률을 그대로 두면 {winner}의 당기 운전자본 효과 "
            f"{_signed(need)} {cases[winner].amount_unit}에서 동률입니다"
            f"(현재 {_signed(a.working_capital_ocf_effect)}, 필요한 변화 {_signed(delta)} {cases[winner].amount_unit}). "
            f"두 효과가 모두 0으로 돌아오고 다른 조건이 같으면 {winner}의 제외 후 마진 {_rate(margins[winner])}와 "
            f"{runner}의 {_rate(margins[runner])}가 표준 마진이 됩니다. 다음 동일 기간의 매출 대비 재고·채권·매입채무 "
            "현금 증감과 투자 자산의 가동·현금 유입을 확인해야 합니다."
        ),
    ]


def _prior_investment_comparison(cases, calculations, history):
    lines = []
    for name, case in cases.items():
        tests = history[name]
        if "prior_capex_fixed_fcf" not in tests:
            continue
        unit = case.amount_unit
        old, new = calculations[name]["prior"], calculations[name]["current"]
        held, prior = tests["prior_capex_fixed_fcf"], old["fcf"]
        margin = (
            f"{held / case.current.revenue * 100:.2f}%"
            if case.current.revenue
            else "미산출"
        )
        line = (
            f"{name} 설비투자만 전년 고정 · {_display(case.current.ocf)} − {_display(case.prior.capex)} = "
            f"{_display(held)} {unit}({margin}). 당기 실제 {_display(new['fcf'])} 대비 {_signed(held - new['fcf'])} {unit}"
        )
        if prior is not None:
            line += f", 전년 실제 {_display(prior)} 대비 {_signed(held - prior)} {unit}"
        adjusted = tests.get("prior_capex_fixed_wc_excluded_fcf")
        if adjusted is not None:
            line += f". 운전자본 제외 계산은 {_display(adjusted)} {unit}"
            if old["wc_excluded_fcf"] is not None:
                line += (
                    f"(전년 대비 {_signed(adjusted - old['wc_excluded_fcf'])} {unit})"
                )
        lines.append(line + ".")
    return lines


def _own_cash_summary(cases, history):
    statements = []
    for name, tests in history.items():
        if "own_ocf_floor" not in tests:
            continue
        unit = cases[name].amount_unit
        text = (
            f"{name} 자체 현금 기준 · {tests['ocf_basis']} 영업현금 마진 "
            f"{_rate(tests['prior_ocf_margin'])} → {_rate(tests['current_ocf_margin'])}. "
            f"현재 매출 고정 시 전년 마진 동률에 필요한 영업현금 "
            f"{_display(tests['own_ocf_floor'])} {unit}, 기준 대비 {_signed(tests['own_ocf_gap'])} {unit}"
        )
        if "own_fcf_margin_floor_ocf" in tests:
            text += f". 전년 FCF 마진까지 회복하려면 {_display(tests['own_fcf_margin_floor_ocf'])} {unit}"
        statements.append(text + ".")
    return statements


def assess_pair(question: str) -> dict | None:
    groups = _groups(question)
    if not groups:
        return None
    cases = {}
    shared_wc_definition = bool(
        re.search(
            r"(?:영업현금(?:흐름)?|OCF|CFO)에\s*(?:포함된|반영된)\s*운전\s*자본",
            question,
            re.IGNORECASE,
        )
        and re.search(
            r"(?:운전\s*자본|WC)\s*(?:제거|제외|차감)", question, re.IGNORECASE
        )
    )
    for name, text in groups:
        case = _parse_case(
            text, require_scope=False, shared_wc_definition=shared_wc_definition
        )
        if case is None:
            return None
        cases[name] = case
    return assess_pair_inputs(cases)


def assess_pair_inputs(
    cases: dict[str, HypothesisInputs], *, sources: dict[str, list[str]] | None = None
) -> dict | None:
    """Compare typed company inputs. Callers may attach independently checked filing URLs."""
    if len(cases) != 2:
        return None
    first, second = cases
    a, b = cases[first], cases[second]
    calculations = {
        name: assess_inputs(case)["calculations"] for name, case in cases.items()
    }
    estimates = {name: item["current"] for name, item in calculations.items()}
    own_history = {name: item["cashTests"] for name, item in calculations.items()}
    ca, cb = estimates[first], estimates[second]
    pa, pb = a.current, b.current
    currency = {first: a.amount_unit, second: b.amount_unit}
    rows, facts, limits = [], [], []
    for label, key in (
        ("매출", "revenue"),
        ("영업현금", "ocf"),
        ("현금 설비투자", "capex"),
        ("순이익", "net_income"),
        ("자사주 매입액", "buyback"),
        ("영업현금 내 일회성 현금", "recurring_ocf_adjustment"),
        ("영업현금 내 운전자본 효과", "working_capital_ocf_effect"),
    ):
        x, y = getattr(pa, key), getattr(pb, key)
        if x is not None or y is not None:
            _row(
                rows,
                label,
                x,
                y,
                "공시 기반 수치 · 회사별 금액 단위"
                if sources
                else "사용자 입력 · 회사별 금액 단위",
                f"{a.amount_unit} | {b.amount_unit}",
            )
    for label, key, interpretation, as_rate in (
        ("표준 FCF", "fcf", "영업현금 − 현금 설비투자", False),
        (
            "일회성 제외 FCF",
            "recurring_fcf",
            "영업현금 내 명시된 일회성을 차감한 FCF",
            False,
        ),
        ("표준 FCF 마진", "fcf_margin", "표준 FCF / 매출", True),
        ("일회성 제외 FCF 마진", "recurring_margin", "일회성 제외 FCF / 매출", True),
        (
            "운전자본 제외 FCF",
            "wc_excluded_fcf",
            "OCF − OCF 내 운전자본 현금효과 − 현금 설비투자",
            False,
        ),
        (
            "운전자본 제외 FCF 마진",
            "wc_excluded_margin",
            "운전자본 제외 FCF / 매출",
            True,
        ),
        ("이익 기준 ROE", "roe", "순이익 / 평균 자기자본", True),
    ):
        if ca[key] is not None or cb[key] is not None:
            _row(
                rows,
                label,
                ca[key],
                cb[key],
                interpretation,
                "%" if as_rate else f"{a.amount_unit} | {b.amount_unit}",
            )
    fcf_roe = {
        name: 100 * item["fcf"] / item["roe_basis"]
        if item["fcf"] is not None
        and item["roe_basis"] is not None
        and item["roe_basis"] > 0
        else None
        for name, item in estimates.items()
    }
    if any(value is not None for value in fcf_roe.values()):
        _row(
            rows,
            "평균 자본 대비 표준 FCF",
            fcf_roe[first],
            fcf_roe[second],
            "현금 비교 지표 · 회계 ROE 및 FCFE와 구분",
        )
    if pa.roe_pct is not None or pb.roe_pct is not None:
        _row(
            rows,
            "경영진 제시 ROE",
            pa.roe_pct,
            pb.roe_pct,
            "제시값 · 조정 정의의 동질성 미확인",
        )
    if not rows:
        return None
    pinned = pa.label and pb.label and pa.label == pb.label
    mismatched = (
        pa.label
        and pb.label
        and pa.label != pb.label
        or a.comparison_basis == "mismatch"
        or b.comparison_basis == "mismatch"
    )
    has_wc = any(
        case.current.working_capital_ocf_effect is not None
        or case.prior.working_capital_ocf_effect is not None
        for case in cases.values()
    )
    relative = []
    other_metrics = []
    if mismatched:
        limits.append(
            f"두 회사의 명시 기간이 다릅니다({pa.label or '미제공'} / {pb.label or '미제공'}). 기간을 맞추기 전에는 우열과 역산을 보류합니다."
        )
    else:
        if not pinned:
            limits.append(
                "두 회사의 기간 길이와 회계 범위가 동일하다는 조건에서 비교합니다. 구체 기간이나 범위가 다르면 순위와 역산을 적용하지 마세요."
            )
        wc_margins = {
            name: item["wc_excluded_margin"] for name, item in estimates.items()
        }
        recurring_margins = {
            name: item["recurring_margin"] for name, item in estimates.items()
        }
        if has_wc and all(value is not None for value in wc_margins.values()):
            basis, margins = "wc_excluded", wc_margins
            standard = {name: item["fcf_margin"] for name, item in estimates.items()}
            if (standard[first] - standard[second]) * (
                margins[first] - margins[second]
            ) < 0:
                facts.append(
                    "운전자본 현금효과를 제외하면 회사 간 마진 우위가 뒤집힙니다."
                )
        elif not has_wc and all(
            value is not None for value in recurring_margins.values()
        ):
            basis, margins = "recurring", recurring_margins
        else:
            basis = "standard"
            margins = {name: item["fcf_margin"] for name, item in estimates.items()}
            limits.append(
                "운전자본 제외 마진 비교에는 양쪽 영업현금에 포함된 운전자본 현금효과가 필요합니다. 제공 범위에서 표준 FCF 마진을 사용합니다."
                if has_wc
                else "두 회사의 반복 FCF 마진 비교에는 영업현금에 포함된 일회성 조정이 모두 필요합니다. 제공 범위에서 표준 FCF 마진을 사용합니다."
            )
        if all(value is not None for value in margins.values()):
            lead, trail = sorted(margins, key=lambda name: margins[name], reverse=True)
            metric = {
                "wc_excluded": "운전자본 제외 FCF 마진",
                "recurring": "일회성 제외 FCF 마진",
            }.get(basis, "표준 FCF 마진")
            if abs(margins[lead] - margins[trail]) < 1e-10:
                facts.append(
                    f"{metric}은 두 회사 모두 {_rate(margins[lead])}로 같습니다."
                )
            else:
                facts.append(
                    f"{metric}은 {lead} {_rate(margins[lead])}, {trail} {_rate(margins[trail])}입니다. "
                    f"{trail}의 마진이 {margins[lead] - margins[trail]:.4f}%p 개선되면 동률이며, 이를 초과하면 역전합니다."
                )
                relative = _cash_break_even(margins, cases, basis)
                facts.extend(relative[:2] if has_wc else relative)
                trailing = cases[trail].current
                target = trailing.capex + trailing.revenue * margins[lead] / 100
                _row(
                    rows,
                    f"{metric} 상대 동률 영업현금",
                    target if trail == first else None,
                    target if trail == second else None,
                    f"{trail}의 매출·현금 설비투자 고정 · {lead}의 현재 마진과 같아지는 수준",
                    f"{a.amount_unit} | {b.amount_unit}",
                )

        else:
            limits.append(
                "같은 정의의 매출·영업현금·설비투자가 양쪽에 있어야 FCF 마진과 동률 기준을 계산할 수 있습니다."
            )
        if ca["roe"] is not None and cb["roe"] is not None:
            other_metrics.extend(
                _crossing(
                    {first: ca["roe"], second: cb["roe"]},
                    "회계 수익성",
                    {
                        first: (ca["roe_basis"], pa.net_income),
                        second: (cb["roe_basis"], pb.net_income),
                    },
                    "이익 기준 ROE",
                    "평균 자기자본",
                    "순이익",
                    currency,
                )
            )
        if all(value is not None for value in fcf_roe.values()):
            other_metrics.extend(
                _crossing(
                    fcf_roe,
                    "현금 창출",
                    {
                        first: (ca["roe_basis"], ca["fcf"]),
                        second: (cb["roe_basis"], cb["fcf"]),
                    },
                    "평균 자본 대비 표준 FCF",
                    "평균 자기자본",
                    "표준 FCF",
                    currency,
                )
            )
        facts.extend(other_metrics)
    historical_rows = (
        ("이전 표준 FCF", "fcf", "이전 영업현금 − 이전 현금 설비투자", False),
        ("이전 표준 FCF 마진", "fcf_margin", "이전 표준 FCF / 이전 매출", True),
        (
            "이전 운전자본 제외 FCF",
            "wc_excluded_fcf",
            "이전 OCF − 포함 운전자본 현금효과 − 이전 현금 설비투자",
            False,
        ),
        (
            "이전 운전자본 제외 FCF 마진",
            "wc_excluded_margin",
            "이전 운전자본 제외 FCF / 이전 매출",
            True,
        ),
    )
    for label, key, formula, as_rate in historical_rows:
        amounts = [calculations[name]["prior"][key] for name in (first, second)]
        if any(value is not None for value in amounts):
            _row(
                rows,
                label,
                amounts[0],
                amounts[1],
                formula,
                "%" if as_rate else f"{a.amount_unit} | {b.amount_unit}",
            )
    # These tests compare each company with its own history, independently
    # of which company leads or whether the two companies share a period.
    for label, key, detail in (
        (
            "자체 전년 영업현금 마진 동률 기준",
            "own_ocf_floor",
            "현재 매출 고정 · 각 회사의 이전 영업현금 마진을 회복할 영업현금",
        ),
        (
            "자체 전년 FCF 마진을 회복할 영업현금",
            "own_fcf_margin_floor_ocf",
            "현재 매출·설비투자 고정 · 각 회사의 이전 FCF 마진 기준",
        ),
        (
            "투자만 전년 수준 고정 · 표준 FCF",
            "prior_capex_fixed_fcf",
            "현재 영업현금 − 이전 현금 설비투자 · 다른 조건 고정",
        ),
        (
            "투자만 전년 수준 고정 · 일회성 제외 FCF",
            "prior_capex_fixed_recurring_fcf",
            "현재 일회성 제외 영업현금 − 이전 현금 설비투자",
        ),
        (
            "투자만 전년 수준 고정 · 운전자본 제외 FCF",
            "prior_capex_fixed_wc_excluded_fcf",
            "현재 OCF − 현재 운전자본 현금효과 − 이전 현금 설비투자",
        ),
        (
            "운전자본 제외 FCF 변화",
            "wc_excluded_fcf_delta",
            "영업현금 변화 − 운전자본 현금효과 변화 − 현금 설비투자 변화",
        ),
        ("표준 FCF 변화", "standard_fcf_delta", "영업현금 변화 − 현금 설비투자 변화"),
    ):
        values = [own_history[name].get(key) for name in (first, second)]
        if any(value is not None for value in values):
            _row(
                rows,
                label,
                values[0],
                values[1],
                detail,
                f"{a.amount_unit} | {b.amount_unit}",
            )
    for name, history in own_history.items():
        if history:
            facts.extend(
                f"{name} · {line}"
                for line in cash_test_notes(history, currency[name])
                if not has_wc
                or not line.startswith(
                    ("투자만 전년", "운전자본 제외 FCF 변화", "선투자 후 회수")
                )
            )

    if (
        not mismatched
        and ca["roe"] is not None
        and cb["roe"] is not None
        and (cash_a := fcf_roe[first]) is not None
        and (cash_b := fcf_roe[second]) is not None
        and (ca["roe"] - cb["roe"]) * (cash_a - cash_b) < 0
    ):
        facts.append(
            "순이익 ROE의 우위와 자본 대비 표준 FCF의 우위가 서로 다릅니다. "
            "감가상각과 현금 설비투자·운전자본 차이, 평균 자본 축소를 분해하기 전에는 어느 쪽의 질이 우월하다고 단정하기 어렵습니다."
        )
    if pa.roe_pct is not None and pb.roe_pct is not None and not mismatched:
        limits.append(
            f"경영진 제시 ROE의 차이는 {first} − {second} {pa.roe_pct - pb.roe_pct:+z.2f}%p입니다. "
            "조정 이익과 자본 정의가 확인될 때까지 이 수치를 손익분기 역산의 기준으로 쓰지 않습니다."
        )
    source_list = [
        [name, url]
        for name in cases
        for url in dict.fromkeys((sources or {}).get(name, []))
    ]
    if source_list:
        source_urls = list(dict.fromkeys(url for _, url in source_list))
        for row in rows:
            row[-1] = source_urls
    if not has_wc:
        limits.append(
            "구조적 우위는 다음 동일 기간 공시에서 현금 조정과 설비투자의 지속 여부를 확인해야 합니다."
        )
    for name, case in cases.items():
        limits.extend(f"{name} · {note}" for note in case.source_notes)
    headlines = [_cash_headline(cases, estimates, mismatched, has_wc)]
    structure = (
        _structural_working_capital(cases, estimates)
        if has_wc and not mismatched
        else []
    )
    capex_fixed = (
        _prior_investment_comparison(cases, calculations, own_history) if has_wc else []
    )
    if capex_fixed and not mismatched:
        increases = [
            f"{name} {_signed(tests['capex_delta'])} {currency[name]}"
            for name, tests in own_history.items()
            if tests.get("capex_delta", 0) > 0
        ]
        if increases:
            capex_fixed.append(
                "선투자 후 회수 가설 · 추가 설비투자는 "
                + ", ".join(increases)
                + "입니다. 단순 비할인 기준으로 미래 누적 증분 영업현금이 각각 이 금액을 넘어야 회수됐다고 볼 수 있습니다. "
                "투자를 전년 수준으로 되돌리는 계산에는 향후 매출·현금 감소 가능성이 반영되지 않습니다."
            )
    notes = headlines + structure + capex_fixed + facts + limits
    if has_wc:
        reversal = [
            line
            for line in facts
            if line == "운전자본 현금효과를 제외하면 회사 간 마진 우위가 뒤집힙니다."
        ]
        scope_limits = [
            line for line in limits if not line.startswith("두 회사의 기간 길이")
        ]
        summary = (
            headlines
            + [_cash_chat_table(cases, calculations, own_history)]
            + reversal
            + structure
            + capex_fixed
            + relative[:2]
            + _own_cash_summary(cases, own_history)
            + other_metrics
            + scope_limits
        )
    else:
        summary = notes
    return {
        "status": "ready",
        "headers": ["항목", first, second, "단위", "계산 근거 및 한계", "출처"],
        "rows": rows,
        "summary": summary,
        "notes": notes,
        "models": [],
        "sources": source_list,
        "calculations": {"firms": estimates, "ownHistory": own_history},
    }
