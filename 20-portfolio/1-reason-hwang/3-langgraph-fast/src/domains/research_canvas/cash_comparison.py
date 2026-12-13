"""Aligned trailing-window counterfactuals, using only reported intervals."""

from .cash_flow import _filing_refs, _prior_period, continuous, millions


def windows(companies):
    if not companies:
        return []
    periods = sorted(
        set.intersection(
            *({(r["start"], r["end"]) for r in c["rows"]} for c in companies)
        )
    )[-4:]
    notes = []
    for c in companies:
        rows = c["rows"]
        current = [r for r in rows if (r["start"], r["end"]) in periods]
        prior = [
            match for r in current if (match := _prior_period(r, rows)) is not None
        ]
        if (
            not continuous(current)
            or not all(prior)
            or not continuous(prior)
            or not continuous(prior[-1:] + current[:3])
        ):
            notes.append(
                f"{c['symbol']} · 연속된 직전·현재 TTM의 동일 기간 비교 불가. 전년 대응 4개 분기의 원공시가 필요합니다."
            )
            continue
        lines = []
        totals = []
        for group in (prior, current):
            sales = (
                sum(r["sales"] for r in group)
                if all(r["sales"] and r["sales"] > 0 for r in group)
                else None
            )
            ocf = sum(r["cfo"] for r in group)
            capex = sum(r["capex"] for r in group)
            cash = ocf - capex
            margin = 100 * cash / sales if sales else None
            amounts = (sales, ocf, capex, cash, margin)
            lines.append(f"{group[0]['start']}~{group[-1]['end']} · " + _line(amounts))
            totals.append(amounts)
        diff = [
            b - a if a is not None and b is not None else None
            for a, b in zip(*totals, strict=True)
        ]
        _, d_ocf, d_capex, d_cash, _ = diff
        assert d_ocf is not None and d_capex is not None and d_cash is not None
        if d_ocf > 0 and d_cash < 0:
            diagnosis = "영업현금은 늘었지만 투자 증가가 이를 넘어 FCF가 줄었습니다."
        elif d_ocf < 0 and d_cash > 0:
            diagnosis = "FCF 개선은 투자 축소에 기대며 영업현금은 악화됐습니다."
        elif d_ocf < 0 < d_capex:
            diagnosis = f"FCF 감소의 영업현금 기여 {100 * d_ocf / d_cash:.1f}%, 투자 증가 기여 {-100 * d_capex / d_cash:.1f}%입니다."
        elif d_cash == 0:
            diagnosis = "두 흐름의 변화가 상쇄됐습니다."
        else:
            diagnosis = (
                "영업현금 변화가 투자 변화를 웃돕니다."
                if d_cash > 0
                else "영업현금 변화가 투자 변화에 못 미칩니다."
            )
        then, now = totals
        if then[0] and now[0]:
            floor = then[1] * now[0] / then[0]
            required = then[3] * now[0] / then[0] + now[2]
            counter = now[1] - then[2]
            notes.append(
                f"{c['symbol']} 자체 회복 기준 · 현재 매출 고정 시 전년 영업현금 마진에 필요한 영업현금 {millions(floor)}백만 USD, "
                f"현재 투자를 유지하며 전년 FCF 마진을 회복하려면 {millions(required)}백만 USD입니다. "
                f"투자만 직전 TTM 수준으로 고정하면 FCF {millions(counter)}백만 USD, 마진 {100 * counter / now[0]:z.2f}%입니다. "
                "선투자 뒤 회수될 수도 있습니다. 다음 실적에서 매출에 맞춰 두 기준을 다시 계산하고, 가동률과 영업현금 마진이 함께 개선되는지 확인하세요. 투자 축소가 미래 매출에 미칠 영향은 반영하지 않았습니다."
            )
        notes.extend(
            [
                f"{c['symbol']} 직전·현재 TTM (USD 백만) · "
                + " → ".join(lines)
                + _filing_refs(prior + current),
                f"{c['symbol']} TTM 변화 (USD 백만) · "
                + _line(diff, True)
                + f". {diagnosis} 연결 기준 분해만으로 특정 투자나 사업이 원인인지는 알 수 없습니다.",
            ]
        )
    return notes


def _line(amounts, delta=False):
    rate = (
        "미확인"
        if amounts[-1] is None
        else f"{amounts[-1]:z.2f}%" + ("p" if delta else "")
    )
    return (
        " / ".join(
            f"{label} {millions(n)}"
            for label, n in zip(
                ("매출", "영업현금", "현금 설비투자", "FCF"), amounts[:4], strict=True
            )
        )
        + " / FCF 마진 "
        + rate
    )
