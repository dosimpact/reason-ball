import pytest

from graph.agents.research_canvas_agent.tools.research.owner_cash import (
    assess_owner_cash,
)

_BASE = (
    "가상 기업에 외부 데이터를 쓰지 마세요. 연간 영업현금흐름 120억원에는 일회성 현금 유입 "
    "20억원이 포함됐습니다. 현금 설비투자 50억원, 주식보상 20억원, 경영진 조정 FCF 100억원. "
    "순부채 30억원, 발행주식 수 100만 주, 현재 주가 50,000원, WACC는 10%, 영구 성장률 0%. "
    "주당 가치를 계산하고 현재가를 설명할 반복 유입, 반증 기준을 알려주세요."
)


def checked(*args):
    report = assess_owner_cash(*args)
    assert report is not None
    return report


def _values(report):
    return {key: value for key, value, _ in report["rows"]}


def test_owner_cash_checks_reported_bridge_required_base_and_dilution_sensitivity():
    result = checked(_BASE)
    assert result["status"] == "ready"
    values = _values(result)
    assert values["표준 FCF = 영업현금 − 현금 설비투자"] == "7,000,000,000.00 KRW"
    assert values["반복 FCF = 반복 영업현금 − 현금 설비투자"] == "5,000,000,000.00 KRW"
    assert (
        values["현재가 정당화에 필요한 현재 연간 반복 FCFF"] == "5,300,000,000.00 KRW"
    )
    assert values["필요 추가 반복 FCF · 현재 반복 FCF 대비"] == "300,000,000.00 KRW"
    assert values["반복 FCF 기준 주당 가치"] == "47,000.00 KRW/주 · 가정상 현재가 미달"
    assert values["반복 FCF에서 SBC 경제적 비용을 차감한 대안 주당 가치"].startswith(
        "27,000.00"
    )
    assert result["models"][0]["rows"][0]["perShare"] == pytest.approx(47_000)


def test_two_field_followup_preserves_prior_terms_and_can_flip_market_comparison():
    first = checked(_BASE)
    updated = checked(
        "일회성 현금 유입 20억원에서 5억원, 현금 설비투자만 48억원으로 정정해 가치 판단을 다시 보여줘.",
        first,
    )
    assert updated["status"] == "ready"
    assert updated["ownerCashInputs"]["values"] == {
        **first["ownerCashInputs"]["values"],
        "one_off": 500_000_000,
        "capex": 4_800_000_000,
    }
    assert (
        _values(updated)["반복 FCF 기준 주당 가치"]
        == "64,000.00 KRW/주 · 가정상 현재가 상회"
    )
    assert "유지한 항목" in str(updated["notes"]) and "할인율" in str(updated["notes"])


def test_explicit_usd_no_mixed_currency_and_cash_outflow_sign():
    result = checked(
        "가상 가정. OCF $125m에는 비반복 현금 유출 5백만 달러가 포함되었습니다. "
        "CapEx $30 million, 경영진 조정 FCF 115백만 USD, SBC $10m. "
        "순현금 $20m, 주식 수 50백만 주, 현재가 $20, 할인율 12%, 영구성장률 2%."
    )
    assert result["status"] == "ready"
    assert result["ownerCashInputs"]["values"]["one_off"] == -5_000_000
    assert (
        _values(result)["반복 FCF = 반복 영업현금 − 현금 설비투자"]
        == "100,000,000.00 USD"
    )
    assert _values(result)["시장 기업가치 = 시가총액 + 순부채"] == "980,000,000.00 USD"


def test_bare_amounts_allow_explicit_common_unit_and_never_hijack_other_valuation():
    result = checked(
        "가상 기업, 금액 단위 억원, 주식 수 단위 만 주, OCF 120에 포함된 일회성 유입 20. "
        "현금설비투자 50, SBC 20, 조정 FCF 100, 순부채 30, 주식 수 100, 현재 주가 50000원. "
        "할인율 10%, 영구성장률 0%, 주당가치는?"
    )
    assert result["status"] == "ready"
    assert _values(result)["반복 FCF 기준 주당 가치"].startswith("47,000.00")
    assert (
        assess_owner_cash(
            "가상 영업현금 10억원 설비투자 5억원 주식보상 2억원 조정 FCF 7억원을 설명"
        )
        is None
    )
    assert (
        assess_owner_cash("가상 FCF −412백만 USD를 즉시 회복과 지연 회복 DCF로 비교")
        is None
    )
    assert (
        assess_owner_cash(
            _BASE.replace(
                "가상 기업에 외부 데이터를 쓰지 마세요. ", "실제 기업입니다. "
            )
        )
        is None
    )


def test_mixed_currency_stale_before_values_and_unconfirmed_adjustments_fail_safely():
    wrong = checked(_BASE.replace("현재 주가 50,000원", "현재 주가 $50"))
    assert wrong["status"] == "invalid"
    old = checked("일회성 유입 50억원에서 5억원으로 변경해줘.", _BASE)
    assert old["status"] == "invalid" and "변경 전 값" in old["error"]
    result = checked(
        _BASE.replace(
            "영업현금흐름 120억원에는 일회성 현금 유입 20억원이 포함됐습니다.",
            "영업현금흐름 120억원. 일회성 현금 유입 20억원은 투자현금입니다.",
        )
    )
    assert result["status"] == "partial"
    assert "반복 FCF 기준 주당 가치" not in _values(result)
    invalid_dcf = checked(_BASE.replace("영구 성장률 0%", "영구 성장률 10%"))
    assert invalid_dcf["status"] == "partial"
    assert "반복 FCF 기준 주당 가치" not in _values(invalid_dcf)


def test_no_one_off_requires_minimum_recurring_evidence_and_preserves_distinct_margins():
    prompt = (
        _BASE.replace(
            "에는 일회성 현금 유입 20억원이 포함됐습니다.",
            ". 동일 기간 매출 500억원.",
        )
        .replace("발행주식 수", "희석주수")
        .replace("현재 주가 50,000원", "주가 90,000원")
    )
    result = checked(prompt)
    vals = _values(result)
    assert vals["표준 FCF / 동일 기간 매출"] == "14.00%"
    assert vals["경영진 조정 FCF / 동일 기간 매출"] == "20.00%"
    assert vals["차이에서 SBC 전액을 뺀 잔차 · 설명 가정"] == "1,000,000,000.00 KRW"
    assert vals["표준 FCF를 반복한다고 가정 주당 가치"].endswith("현재가 미달")
    assert vals["경영진 조정 FCF가 전액 반복된다고 가정 주당 가치"].endswith(
        "현재가 상회"
    )
    assert "2,300,000,000.00 KRW 이상 (76.67%)" in " ".join(result["summary"])
    assert "성장 투자 구분" in " ".join(result["notes"])


def test_accepts_market_equity_with_explicitly_missing_shares_but_refuses_inconsistent_quote():
    prompt = _BASE.replace(
        "발행주식 수 100만 주, 현재 주가 50,000원", "시가총액 500억원"
    )
    report = checked(prompt)
    assert (
        _values(report)["시장 기업가치 = 시가총액 + 순부채"] == "53,000,000,000.00 KRW"
    )
    assert not report["models"]
    failed = checked(
        _BASE.replace("현재 주가 50,000원", "현재 주가 50,000원, 시가총액 400억원")
    )
    assert failed["status"] == "invalid"


def test_fixed_cash_investment_or_operations_require_opposite_exact_deltas():
    from graph.agents.research_canvas_agent.tools.research.cash_flow import bridge

    owner = checked(_BASE)
    case = _values(owner)
    assert case["조정 FCF 달성 · 설비투자 고정 시 필요한 영업현금"] == "15,000,000,000.00 KRW"
    assert case["조정 FCF 달성 · 영업현금 고정 시 설비투자 한도"] == "2,000,000,000.00 KRW"
    text = " ".join(owner["summary"])
    assert "+3,000,000,000.00 KRW" in text and "-3,000,000,000.00 KRW" in text
    assert "두 항목을 고정하면 FCF는 7,000,000,000.00 KRW" in text
    simple = bridge(
        "가상 영업현금 120억원 현금설비투자 50억원 조정 FCF 100억원이 반복되려면 "
        "현금설비투자 고정 시 필요한 영업현금과 반대 경우를 계산"
    )
    assert simple is not None
    simple_rows = _values(simple)
    assert simple_rows["조정 FCF 달성 · 설비투자 고정 시 필요한 영업현금"] == "150.00"
    assert simple_rows["조정 FCF 달성 · 영업현금 고정 시 설비투자 한도"] == "20.00"
    assert "일회성 지출의 미재발" in simple["notes"][0]
    assert "차액 30.00억원만큼" in simple["notes"][0]


def test_adjustment_threshold_declines_impossible_negative_capex_and_keeps_signed_deltas():
    from graph.agents.research_canvas_agent.tools.research.perpetuity import (
        recurrence_bridge,
    )

    conclusion, paths, table = recurrence_bridge(90, 30, 120, "억원")
    assert "60.00억원" in conclusion and "음수 설비투자는 불가능" in paths
    assert table["조정 FCF 달성 · 영업현금 고정 시 설비투자 한도"] == -30
    conclusion, paths, table = recurrence_bridge(80, 30, 40, "억원")
    assert "더 낮은 조정 FCF" in conclusion
    assert "-10.00억원" in paths and "+10.00억원" in paths
    assert table["조정 FCF 달성 · 고정 영업현금에서 설비투자 증감"] == 10
