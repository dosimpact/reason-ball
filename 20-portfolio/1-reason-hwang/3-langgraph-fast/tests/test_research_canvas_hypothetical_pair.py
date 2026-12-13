from domains.research_canvas.hypothesis import HypothesisInputs, HypothesisPeriod
from graph.agents.research_canvas_agent.tools.research.hypothetical_pair import (
    assess_pair,
    assess_pair_inputs,
)

_BASE = (
    "가상 기업 두 곳을 비교한다. 금액 단위 억원. "
    "청솔사는 2025년 매출 1000, OCF 180, CAPEX 70, 순이익 80, 평균 자본 500, ROE 24%. "
    "누리사는 2025년 매출 1200, OCF 170, CAPEX 70, 순이익 110, 평균 자본 550, ROE 20%. "
    "어느 지표에서 선두가 바뀌는 최소 격차?"
)


def test_pair_reversal_uses_correct_fixed_denominators():
    report = assess_pair(_BASE)
    assert report is not None
    assert report["headers"][1:3] == ["청솔", "누리"]
    notes = " ".join(report["notes"])
    assert "동률 기준은 202 억원" in notes
    assert "38 억원까지 32 억원 줄여야" in notes
    assert "순이익 동률 기준은 100 억원" in notes
    assert "표준 FCF 동률 기준은 121 억원" in notes
    assert "우위가 서로 다릅니다" in notes
    assert "경영진 제시 ROE의 차이는" in notes


def test_generic_entity_names_and_interleaved_inputs():
    report = assess_pair(
        "가상 비교, 모든 금액은 백만 USD. ALPHA는 매출 1000, BETA는 매출 1200. "
        "ALPHA는 영업현금 180, 설비투자 70. BETA는 영업현금 170, 설비투자 70."
    )
    assert report is not None
    assert report["headers"][1:3] == ["ALPHA", "BETA"]
    assert "동률 기준은 202 백만 USD" in " ".join(report["summary"])


def test_one_time_adjustment_can_reverse_order_using_normalized_values():
    q = _BASE.replace("OCF 180, CAPEX", "OCF 180, OCF에 포함된 일회성 유입 40, CAPEX")
    q = q.replace("OCF 170, CAPEX", "OCF 170, OCF에 포함된 일회성 유입 0, CAPEX")
    report = assess_pair(q)
    assert report is not None
    notes = " ".join(report["summary"])
    assert "일회성 제외 FCF 마진은 누리 8.33%, 청솔 7.00%" in notes
    assert "청솔의 매출·현금 설비투자를 고정" in notes
    assert "동률 기준은 153.3333 억원" in notes


def test_period_and_missing_currency_safety():
    result = assess_pair(_BASE.replace("누리사는 2025년", "누리사는 2025년 3분기"))
    assert result is not None
    notes = " ".join(result["summary"])
    assert "우열과 역산을 보류" in notes
    assert "동률 기준은 202" not in notes
    assert assess_pair("보고서에서 두 회사의 ROE를 찾아줘.") is None


def test_typed_pair_reuses_verified_source_ranges_without_converting_units():
    common = {
        "ocf": 100,
        "capex": 40,
        "revenue": 300,
        "net_income": 30,
        "avg_equity": 200,
        "label": "공통 분기",
    }
    cases = {
        "첫째": HypothesisInputs(
            current=HypothesisPeriod.model_validate(common),
            currency="USD",
            amount_unit="백만 USD",
        ),
        "둘째": HypothesisInputs(
            current=HypothesisPeriod.model_validate({**common, "revenue": 400}),
            currency="KRW",
            amount_unit="억원",
        ),
    }
    urls = {
        "첫째": [
            "https://www.sec.gov/Archives/edgar/data/1/000000000000000001/one.htm"
        ],
        "둘째": [
            "https://www.sec.gov/Archives/edgar/data/2/000000000000000002/two.htm"
        ],
    }
    report = assess_pair_inputs(cases, sources=urls)
    assert report is not None
    fcf_match = next(r for r in report["rows"] if r[0] == "표준 FCF")
    assert fcf_match[1:4] == ["60", "60", "백만 USD | 억원"]
    assert set(fcf_match[-1]) == set(urls["첫째"] + urls["둘째"])
    assert "동률 기준은 120 억원" in " ".join(report["summary"])
