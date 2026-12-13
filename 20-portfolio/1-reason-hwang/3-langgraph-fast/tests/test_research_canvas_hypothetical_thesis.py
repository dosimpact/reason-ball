import pytest

from domains.research_canvas.hypothesis import assess_inputs
from graph.agents.research_canvas_agent.tools.research.hypothetical_thesis import (
    assess_followup,
    assess_hypothesis,
)

_KRW = (
    "가상 기업의 매출이 전년 1,000억원, 올해 1,200억원. OCF는 작년 130억원, 올해 180억원이고 "
    "CapEx는 작년 60억원, 올해 80억원이다. 올해 OCF에 포함된 일회성 유입 35억원. "
    "현금흐름의 질을 비교하고 반증 기준을 알려줘."
)
_USD = (
    "가정: 금액 단위 백만 USD, 주식 수 단위 백만 주. "
    "2024년 매출 1000, 영업현금 140, CAPEX 80, 순이익 90, 평균 자기자본 600, 기말 주식 수 100. "
    "2025년 매출 1200, 영업현금 150, 설비투자 100, 당기순이익 90, 평균 자기자본 450, "
    "자사주 매입 60, 기말 주식 수 103, 신규 발행 주식 수 8, 매입 주식 수 5. "
    "대안과 판단이 뒤집히는 기준."
)


def test_ordinary_bridge_not_intercepted_and_one_time_cash_is_scoped():
    simple = "가상 매출 1,000억원 영업현금흐름 180억원 설비투자 120억원 주식보상 30억원 FCF 90억원 검증."
    assert assess_hypothesis(simple) is None
    report = assess_hypothesis(_KRW)
    assert report is not None
    assert report["calculations"]["current"]["fcf"] == 100
    assert report["calculations"]["current"]["recurring_fcf"] == 65
    assert report["calculations"]["prior"]["recurring_fcf"] is None
    assert "이전 기간의 일회성 영업현금이 15.8333 억원 이상" in str(report["notes"])
    assert any(
        row[0] == "현금 설비투자" and row[1:3] == ["60", "80"] for row in report["rows"]
    )
    unsupported = assess_hypothesis(
        _KRW.replace("OCF에 포함된 일회성 유입", "투자활동의 일회성 유입")
    )
    assert unsupported is not None
    assert unsupported["calculations"]["current"]["recurring_fcf"] is None
    assert not unsupported["sources"]
    outflow = assess_hypothesis(_KRW.replace("일회성 유입", "일회성 유출"))
    assert outflow is not None
    assert outflow["calculations"]["current"]["recurring_fcf"] == 135


def test_roe_decomposition_buyback_and_reversal_threshold():
    report = assess_hypothesis(_USD)
    assert report is not None
    estimate = report["calculations"]
    assert estimate["prior"]["fcf"] == 60 and estimate["current"]["fcf"] == 50
    assert estimate["prior"]["roe"] == 15 and estimate["current"]["roe"] == 20
    assert estimate["current"]["net_issued"] == 3
    summary = " ".join(report["summary"])
    assert "평균 자본 변화 효과 +5.00%p" in summary
    assert "잔액은 -10 백만 USD" in summary
    assert "발행이 5 백만 주보다 적어야" in summary
    assert "영업현금이 172 백만 USD 이상" in summary


def test_structured_equity_mean_and_annual_quarter_guard():
    report = assess_inputs(
        {
            "current": {
                "net_income": 14,
                "opening_equity": 140,
                "closing_equity": 60,
                "ending_shares": 20,
            },
            "prior": {"net_income": 30, "avg_equity": 150, "ending_shares": 30},
            "comparison_basis": "mismatch",
            "currency": "EUR",
            "amount_unit": "백만 EUR",
        }
    )
    assert report["calculations"]["current"]["roe"] == 14
    assert "기간 길이 또는 범위가 다르므로" in str(report["summary"])
    assert all("ROE 변화" not in line for line in report["summary"])


def test_followup_preserves_earlier_period_explicit_units_and_other_fields():
    report = assess_followup(_USD, "OCF만 190으로 바꿔.")
    assert report is not None
    assert report["calculations"]["prior"]["fcf"] == 60
    assert report["calculations"]["current"]["fcf"] == 90
    assert report["calculations"]["current"]["roe"] == 20
    both = assess_followup(_USD, "OCF 190으로 바꿔. 매출 1,300백만 달러로 수정.")
    assert both is not None
    assert both["calculations"]["current"]["fcf_margin"] == pytest.approx(
        90 / 1300 * 100
    )
    new_scale = assess_followup(_USD, "설비투자 0.2십억USD로 변경.")
    assert new_scale is not None
    assert new_scale["calculations"]["current"]["fcf"] == -50
    arrow = assess_followup(_USD, "OCF 150에서 200으로 변경.")
    assert arrow is not None
    assert arrow["calculations"]["current"]["fcf"] == 100


@pytest.mark.parametrize(
    "change",
    [
        "전년 OCF 200으로 수정.",
        "OCF 151에서 200으로 변경.",
        "올해 OCF 200억원으로 바꿔.",
        "당기 OCF 190으로, 당기 OCF 210으로 변경.",
        "매출만 1,300으로 바꿔. OCF 25로 바꿔.",
        "2027년 OCF 200으로 변경.",
        "OCF 200",
    ],
)
def test_ambiguous_or_out_of_scope_replacements_do_not_overwrite(change):
    assert assess_followup(_USD, change) is None


def test_no_inferred_missing_money_scale_or_cash_ranking():
    assert assess_followup(_KRW, "OCF만 200으로 변경.") is None
    report = assess_followup(_KRW, "OCF만 200억원으로 변경.")
    assert report is not None
    assert report["calculations"]["current"]["recurring_fcf"] == 85
    mixed = _KRW.replace("1,200억원", "1,200만 달러")
    assert assess_hypothesis(mixed) is None
