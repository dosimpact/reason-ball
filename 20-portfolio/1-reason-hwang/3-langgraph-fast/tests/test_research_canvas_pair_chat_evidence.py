"""Pair answers keep both accounting definitions and counterfactuals visible in chat."""

from graph.agents.research_canvas_agent.tools.research.hypothetical_pair import (
    assess_pair,
)


def _question(first="솔빛", second="바다"):
    return (
        "가상 비교. 금액은 억원. "
        f"{first}는 2024년 매출 900, OCF 160, CapEx 60, OCF에 포함된 운전자본 현금효과 -5. "
        f"{first}는 2025년 매출 1200, OCF 180, CapEx 95, OCF에 포함된 운전자본 현금효과 -30. "
        f"{second}는 2024년 매출 800, OCF 130, CapEx 55, OCF에 포함된 운전자본 현금효과 0. "
        f"{second}는 2025년 매출 1000, OCF 184, CapEx 74, OCF에 포함된 운전자본 현금효과 +25. "
        "두 회사의 표준과 운전자본 제외 마진, 투자 확대로 본업이 약해졌다는 주장과 반증."
    )


def test_chat_reconciles_two_years_and_solves_reversal_with_unequal_sales():
    r = assess_pair(_question())
    assert r is not None
    text = "\n\n".join(r["summary"])
    headline = r["summary"][0]
    assert "낮으면 바다 우위, 높으면 솔빛 우위" in text
    assert "바다 우위" in headline and "솔빛 우위" in headline
    assert "투자 확대가 본업 악화" in headline and "판정할 수 없습니다" in headline
    assert (
        "| 표준 FCF · 마진 | 100 (11.11%) → 85 (7.08%) | 75 (9.38%) → 110 (11.00%) |"
        in text
    )
    assert (
        "| 운전자본 제외 FCF · 마진 | 105 (11.67%) → 115 (9.58%) | 75 (9.38%) → 85 (8.50%) |"
        in text
    )
    assert (
        "| ΔOCF − Δ설비투자 = Δ표준 FCF | +20 − (+35) = -15 | +54 − (+19) = +35 |"
        in text
    )
    assert "+20 − (-25) − (+35) = +10" in text
    assert "대비 +20 억원" in text and "전년 실제 100" in text
    assert "운전자본률 격차가 -1.0833%p일 때 표준 마진 동률" in text
    assert "현재 -30, 필요한 변화 +47" in text
    assert "미래 누적 증분 영업현금" in text
    assert "자사주" not in text
    assert not any(line.startswith("|") for line in r["notes"])


def test_missing_working_capital_and_incompatible_periods_cannot_trigger_rank_reversal():
    missing = _question().replace(
        "OCF에 포함된 운전자본 현금효과 +25", "운전자본 효과 미제공"
    )
    r = assess_pair(missing)
    assert r is not None
    text = "\n\n".join(r["summary"])
    assert "운전자본 제외 마진은 미판정" in r["summary"][0]
    assert "운전자본률 격차가" not in text

    mismatched = _question().replace("바다는 2025년", "바다는 2025년 3분기")
    r = assess_pair(mismatched)
    assert r is not None
    assert "보류" in r["summary"][0]
    assert "운전자본률 격차가" not in "\n\n".join(r["summary"])
