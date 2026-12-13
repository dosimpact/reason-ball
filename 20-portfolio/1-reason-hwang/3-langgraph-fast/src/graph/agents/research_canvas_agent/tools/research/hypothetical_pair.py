"""Compare an explicitly labeled pair and solve fixed-input reversal conditions."""

import re

from domains.research_canvas.hypothesis import HypothesisInputs, assess_inputs

from .hypothetical_thesis import _parse_case

_NAME = r"(?:[A-Za-z][A-Za-z0-9.\-]{0,14}|[가-힣]{1,10}?)"
_STAT = (
    r"매출|(?:영업활동\s*현금흐름|영업현금|OCF|CFO)|FCF|설비투자|CapEx|"
    r"(?:평균|기말|기초)\s*(?:자기)?자본|순이익|ROE|금액\s*단위|"
    r"전년|직전|현재|최근|올해|작년|TTM|(?:19|20)\d{2}년"
)
_ENTITY = re.compile(
    rf"(?<!\w)(?:(?:회사|기업)\s*(?P<prefix>{_NAME})(?:은|는)?\s*[:：]?|"
    rf"(?P<suffix>{_NAME})\s*(?:회사|기업|사)(?:은|는|가|의)?\s*[:：]?|(?P<label>{_NAME})\s*[:：]|(?P<short>[A-Za-z][A-Za-z0-9.\-]{{0,14}})(?:은|는|의))"
    rf"\s*(?={_STAT})",
    re.IGNORECASE,
)


def _groups(question):
    if not re.search(
        r"가상|hypothetical|(?:비교)?\s*가정\s*[:：]|예제", question, re.IGNORECASE
    ):
        return None
    entries = list(_ENTITY.finditer(question))
    if not entries:
        return None
    prefix = question[: entries[0].start()]
    sections: dict[str, list[str]] = {}
    for idx, match in enumerate(entries):
        name = next(label for label in match.groups() if label)
        end = entries[idx + 1].start() if idx + 1 < len(entries) else len(question)
        sections.setdefault(name, []).append(question[match.end() : end])
    if len(sections) != 2 or set(sections).intersection(
        {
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
        }
    ):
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


def _cash_break_even(margins, cases, normalized):
    lead, trail = sorted(margins, key=lambda name: margins[name], reverse=True)
    if abs(margins[lead] - margins[trail]) < 1e-10:
        return []
    trailing = cases[trail]
    p = trailing.current
    assumed_adjustment = p.recurring_ocf_adjustment if normalized else 0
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
    cfo_name = "일회성 제외 영업현금" if normalized else "영업현금"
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


def assess_pair(question: str) -> dict | None:
    groups = _groups(question)
    if not groups:
        return None
    cases = {}
    for name, text in groups:
        case = _parse_case(text, require_scope=False)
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
    estimates = {
        name: assess_inputs(case)["calculations"]["current"]
        for name, case in cases.items()
    }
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
    if mismatched:
        limits.append(
            f"두 회사의 명시 기간이 다릅니다({pa.label or '미제공'} / {pb.label or '미제공'}). 기간을 맞추기 전에는 우열과 역산을 보류합니다."
        )
    else:
        if not pinned:
            limits.append(
                "두 회사의 기간 길이와 회계 범위가 동일하다는 조건에서 비교합니다. 구체 기간이나 범위가 다르면 순위와 역산을 적용하지 마세요."
            )
        margins = {name: item["recurring_margin"] for name, item in estimates.items()}
        normalized = all(value is not None for value in margins.values())
        if not normalized:
            margins = {name: item["fcf_margin"] for name, item in estimates.items()}
            limits.append(
                "두 회사의 반복 FCF 마진 비교에는 영업현금에 포함된 일회성 조정이 모두 필요합니다. 제공 범위에서 표준 FCF 마진을 사용합니다."
            )
        if all(value is not None for value in margins.values()):
            lead, trail = sorted(margins, key=lambda name: margins[name], reverse=True)
            metric = "일회성 제외 FCF 마진" if normalized else "표준 FCF 마진"
            if abs(margins[lead] - margins[trail]) < 1e-10:
                facts.append(
                    f"{metric}은 두 회사 모두 {_rate(margins[lead])}로 같습니다."
                )
            else:
                facts.append(
                    f"{metric}은 {lead} {_rate(margins[lead])}, {trail} {_rate(margins[trail])}입니다. "
                    f"{trail}의 마진이 {margins[lead] - margins[trail]:.4f}%p 개선되면 동률이며, 이를 초과하면 역전합니다."
                )
                facts.extend(_cash_break_even(margins, cases, normalized))
        else:
            limits.append(
                "같은 정의의 매출·영업현금·설비투자가 양쪽에 있어야 FCF 마진과 동률 기준을 계산할 수 있습니다."
            )
        if ca["roe"] is not None and cb["roe"] is not None:
            facts.extend(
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
            facts.extend(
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
    limits.append(
        "구조적 우위를 확인하려면 다음 동일 기간 공시에서 일회성·운전자본·설비투자의 지속과 자사주 매입 이후 희석 주식 수를 확인하세요."
    )
    summary = facts + limits
    return {
        "status": "ready",
        "headers": ["항목", first, second, "단위", "계산 근거 및 한계", "출처"],
        "rows": rows,
        "summary": summary,
        "notes": summary,
        "models": [],
        "sources": source_list,
        "calculations": {"firms": estimates},
    }
