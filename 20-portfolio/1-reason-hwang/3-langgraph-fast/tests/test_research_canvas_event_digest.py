from domains.research_canvas.event_digest import digest


def _as_filed(label, quote):
    return (
        f"{label} · 반복성 미분류 · 2025-09-30 기준 · [10-Q MD&A · 제출 2025-11-04]"
        f"(https://www.sec.gov/Archives/edgar/data/123/example.htm) · “{quote}”"
    )


def test_arranges_fines_fire_and_segment_effects_without_cash_or_cost_double_count():
    events = [
        _as_filed(
            "보안·운영 사건",
            "The change in operating cash flow included a $1.2 billion decrease in net income, including "
            "$160 million for administrative fines that remained unpaid as of September 30, 2025, "
            "and $60 million of losses resulting from a fulfillment center fire.",
        ),
        _as_filed(
            "보안·운영 사건",
            "Cost of sales included a $12 million inventory loss resulting from the fulfillment center fire.",
        ),
        _as_filed(
            "부문 실적·수익성",
            "Retail segment adjusted EBITDA was $220 million, down $10 million YoY, with a margin of 6.2%, down 30 bps YoY.",
        ),
        _as_filed(
            "부문 실적·수익성",
            "New Services segment adjusted EBITDA losses were $55 million, improving $12 million YoY.",
        ),
    ]
    result = digest(events)
    assert len(result) == 4
    assert "미지급" in result[0] and "160백만 USD" in result[0]
    assert "60백만 USD" in result[0] and "12백만 USD" in result[0] and "합산하지 않음" in result[0]
    assert "순손익 1,200백만 USD" in result[1] and "증감액과 구분" in result[1]
    assert "220백만 USD" in result[2] and "−0.30%p" in result[2]
    assert "손실 55백만 USD, 전년 동기 대비 12백만 USD 개선" in result[2]
    assert "중복 차감하지 않습니다" in result[3] and "가설을 지지" in result[3]
    assert "“" not in " ".join(result) and "https://" not in " ".join(result)


def test_does_not_claim_unpaid_if_payment_status_belongs_to_other_obligation():
    events = [_as_filed(
        "규제·법적 비용",
        "We paid $7 million for administrative fines, and $14 million of remediation invoices remained unpaid.",
    )]
    result = digest(events)
    assert "7백만 USD" in result[0] and "보고기간 말 현재 미지급" not in result[0]
    assert "14백만 USD" not in " ".join(result)


def test_unknown_numeric_scope_uses_disclosed_qualitative_label_only():
    event = _as_filed(
        "구조조정·일회 조정",
        "Management described integration costs and lower margins during the acquisition transition.",
    )
    result = digest([event, "숫자 77.0과 연결되지 않는 해설"])
    assert result and "구조조정·일회 조정" in result[0]
    assert "77.0" not in " ".join(result) and "Management described" not in " ".join(result)
    assert digest(["원문이 없는 해설"]) == []
