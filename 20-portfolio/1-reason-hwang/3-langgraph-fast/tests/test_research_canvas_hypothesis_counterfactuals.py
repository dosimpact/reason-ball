import pytest

from domains.research_canvas.hypothesis import assess_inputs
from graph.agents.research_canvas_agent.tools.research.hypothetical_pair import (
    assess_pair,
)
from graph.agents.research_canvas_agent.tools.research.hypothetical_thesis import (
    assess_followup,
    assess_hypothesis,
)


def test_pair_tests_own_cash_margin_independently_of_pair_reversal():
    question = (
        "가상 비교. 금액 단위 억원. "
        "ALPHA는 2024년 매출 1000, OCF 180, 현금 설비투자 70. "
        "ALPHA는 2025년 매출 1200, OCF 200, 현금 설비투자 100. "
        "BETA는 2024년 매출 1000, OCF 120, 현금 설비투자 70. "
        "BETA는 2025년 매출 1100, OCF 145, 현금 설비투자 90. "
        "누가 우위인지, 각 회사 본업 악화 여부와 반증 기준이 무엇인지 비교."
    )
    result = assess_pair(question)
    assert result is not None
    a, b = (result["calculations"]["ownHistory"][k] for k in ("ALPHA", "BETA"))
    assert a["own_ocf_floor"] == pytest.approx(216)
    assert a["own_ocf_gap"] == pytest.approx(-16)
    assert b["own_ocf_floor"] == pytest.approx(132)
    assert b["own_ocf_gap"] == pytest.approx(13)
    assert a["prior_capex_fixed_fcf"] == 130
    assert b["prior_capex_fixed_fcf"] == 75
    assert a["own_fcf_margin_floor_ocf"] == pytest.approx(232)
    commentary = " ".join(result["notes"])
    assert "이를 초과하면 역전합니다" in commentary
    assert "선투자 후 회수 해석" in commentary


def test_cash_counterfactual_normalization_and_missing_prior_fields():
    case = {
        "prior": {
            "revenue": 100,
            "ocf": 25,
            "capex": 10,
            "recurring_ocf_adjustment": 5,
        },
        "current": {
            "revenue": 160,
            "ocf": 35,
            "capex": 18,
            "recurring_ocf_adjustment": 4,
        },
    }
    tests = assess_inputs(case)["calculations"]["cashTests"]
    assert tests["own_ocf_floor"] == 32
    assert tests["own_ocf_gap"] == -1
    assert tests["own_fcf_margin_floor_ocf"] == 34
    assert tests["prior_capex_fixed_fcf"] == 25
    assert tests["prior_capex_fixed_recurring_fcf"] == 21
    assert (
        assess_inputs({**case, "comparison_basis": "mismatch"})["calculations"][
            "cashTests"
        ]
        == {}
    )


_BUYBACK = (
    "가상 기업의 금액 단위 백만 USD, 주식 수 단위 백만 주. "
    "2024년 평균 총자산 1200, 평균 자기자본 600, 순이익 96, ROA 8%, ROE 16%, "
    "희석 가중평균 주식 수 100. "
    "2025년 평균 총자산 1500, 평균 자기자본 500, 순이익 90, ROA 6%, ROE 18%, "
    "자사주 매입 60, 희석 가중평균 주식 수 80. "
    "저가 잉여자본 환원이라는 유리한 반론과 본업 악화 판단을 뒤집을 조건."
)


def test_buyback_metrics_and_followup_preserve_denominators():
    result = assess_hypothesis(_BUYBACK)
    assert result is not None
    calc = result["calculations"]
    assert calc["current"]["roa"] == 6
    tests = calc["buybackTests"]
    assert tests["prior_leverage"] == 2
    assert tests["roe_at_prior_leverage"] == 12
    assert tests["roa_to_hold_roe_at_prior_leverage"] == 9
    assert tests["income_to_hold_roe_at_prior_leverage"] == 135
    assert tests["income_to_recover_prior_roe"] == 120
    assert tests["income_to_hold_current_per_share_at_prior_shares"] == 112.5
    assert tests["income_to_recover_prior_per_share"] == 76.8
    assert "내재가치보다 낮은 가격" in " ".join(result["summary"])
    edit = assess_followup(_BUYBACK, "순이익만 96으로 수정.")
    assert edit is not None
    assert edit["calculations"]["buybackTests"][
        "income_to_hold_roe_at_prior_leverage"
    ] == pytest.approx(144)


def test_reported_roa_roe_prior_leverage_and_non_eps_share_basis():
    result = assess_hypothesis(
        "가상 기업의 금액 단위 억원, 주식 수 단위 백만 주. 전년 ROA 8%, ROE 16%, 순이익 96, 주식 수 100. "
        "올해 평균 총자산 1500, 순이익 90, ROE 18%, 주식 수 80, 자사주 매입 40. 반증 조건을 계산."
    )
    assert result is not None
    tests = result["calculations"]["buybackTests"]
    assert tests["prior_leverage"] == 2
    assert "동일 순이익" in tests["prior_leverage_basis"]
    assert tests["income_to_hold_roe_at_prior_leverage"] == 135
    assert tests["share_basis"] == "사용자 입력 주식 수"
    assert "회계 EPS와 구분" in " ".join(result["summary"])


def test_signed_wc_and_common_revenue_show_the_two_rankings():
    for names in [("누리", "마루"), ("A", "B")]:
        first, second = names
        q = (
            "가상 두 회사. 금액은 억원, 전년→올해 매출은 둘 다 800→1000. "
            f"{first}는 영업현금흐름 130→160, 현금 설비투자 50→90, OCF에 포함된 운전자본 현금효과 0→−25. "
            f"{second}는 OCF 130→170, CapEx 50→75, 운전자본 현금효과 0→+30. "
            "보고와 WC제거 FCF 및 마진을 비교하고 반증해줘."
        )
        r = assess_pair(q)
        assert r is not None and r["headers"][1:3] == [first, second]
        firms = r["calculations"]["firms"]
        assert [firms[name]["fcf"] for name in names] == [70, 95]
        assert [firms[name]["wc_excluded_fcf"] for name in names] == [95, 65]
        assert [firms[name]["wc_excluded_margin"] for name in names] == [9.5, 6.5]
        assert "우위가 뒤집힙니다" in " ".join(r["summary"])
        assert "양쪽 OCF에 포함됐다는 공통 정의를 가정했습니다" in " ".join(
            r["summary"]
        )
        assert [
            r["calculations"]["ownHistory"][name]["own_ocf_gap"] for name in names
        ] == [22.5, -22.5]
        assert any(
            row[0] == "운전자본 제외 FCF 마진 상대 동률 영업현금" for row in r["rows"]
        )
        assert [
            r["calculations"]["ownHistory"][name]["wc_excluded_fcf_delta"]
            for name in names
        ] == [15, -15]


@pytest.mark.parametrize(
    "common",
    ["매출은 두 회사 공통 800→1000", "매출(공통) 800→1000", "매출은 공통으로 800→1000"],
)
def test_common_revenue_variants_do_not_absorb_company_fields(common):
    r = assess_pair(
        f"가상 기업 두 곳. 금액은 억원. {common}. A는 OCF 130→160, CapEx 50→90. B는 OCF 130→170, CapEx 50→75. 비교해줘."
    )
    assert r is not None
    assert r["calculations"]["ownHistory"]["A"]["own_ocf_floor"] == 162.5
    assert r["calculations"]["ownHistory"]["B"]["own_ocf_floor"] == 162.5


def test_eps_conversion_and_observed_net_debt_for_generic_own_history():
    r = assess_hypothesis(
        "가상 기업. 금액은 억원, 주식 수는 만 주. 전년→올해 순이익 100→90, "
        "평균 자기자본 500→300, 평균 총자산 1000→1100, 가중평균 주식 수 1000→750, "
        "순부채 −50→+100, 자사주 매입 300. ROE와 EPS 상승의 반론과 저평가를 판단해줘."
    )
    assert r is not None
    metrics = r["calculations"]["buybackTests"]
    assert metrics["prior_per_share"] == pytest.approx(1_000)
    assert metrics["current_per_share"] == pytest.approx(1_200)
    assert metrics["per_share_at_prior_shares"] == pytest.approx(900)
    assert metrics["net_debt_delta"] == 150
    assert metrics["roe_at_prior_leverage"] == pytest.approx(180 / 1100 * 100)
    assert metrics["income_to_hold_roe_at_prior_leverage"] == pytest.approx(165)
    assert "저평가 판정을 보류" in " ".join(r["summary"])


def test_working_capital_without_ocf_inclusion_is_neither_imputed_nor_called_recurring():
    text = (
        "가상 기업의 금액은 억원. 매출 100, 영업현금흐름 20, 설비투자 8, "
        "운전자본 현금효과 −3. 이 현금흐름에 일회성이 있는지 판단해줘."
    )
    r = assess_hypothesis(text)
    assert r is not None
    assert r["calculations"]["current"]["fcf"] == 12
    assert r["calculations"]["current"]["wc_excluded_fcf"] is None
    assert r["calculations"]["current"]["recurring_fcf"] is None
