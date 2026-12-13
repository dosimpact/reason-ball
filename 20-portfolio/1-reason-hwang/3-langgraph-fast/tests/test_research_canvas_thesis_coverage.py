import pytest

from graph.agents.research_canvas_agent.tools.research import cash_flow as flow
from graph.agents.research_canvas_agent.tools.research.perpetuity import sbc_hypotheses
from graph.agents.research_canvas_agent.tools.research.thesis_coverage import extract


@pytest.mark.parametrize("gap,plus,minus", [(-21, -42, 0), (21, 0, 42), (7, -14, 28)])
def test_opposite_adjustments(gap, plus, minus):
    note = sbc_hypotheses(gap, 21, "억원")
    assert (
        f"가산했다면 잔차 {plus}억원" in note and f"차감했다면 잔차 {minus}억원" in note
    )
    assert "단정할 수 없" in note and "희석" in note
    assert "추정하지" in sbc_hypotheses(gap, None, "억원")


def test_local_no_silent_merge_or_generated_values():
    text = "가상 두 기업을 비교. 가람은 OCF 50억원, 나루는 설비투자 19억원."
    assert flow.intent(text) == "hypothesis"
    with pytest.raises(ValueError):
        extract(
            text, {"companies": [{"name": "가람", "current": {"ocf": 52, "capex": 19}}]}
        )


def test_two_edits_use_prior_confirmed_prompt_only():
    text = "가상기업. 영업현금 140억원에 일회성 현금 유입 30억원이 포함. 설비투자 60억원, 주식보상 12억원, 조정 FCF 100억원, 순부채 60억원, 주식 수 100만 주, 현재가 50000원, WACC 10%, 영구 성장률 0%."
    _, _, r = flow.plan_context(
        "순부채 20억원, 일회성 현금 유입 5억원으로 수정해 적정가와 필요 반복 현금을 갱신해줘.",
        {
            "newCanvas": False,
            "history": [
                {"role": "user", "text": text},
                {"role": "assistant", "text": "순부채는 100억원"},
            ],
        },
        [],
    )
    assert r and r["ownerCashInputs"]["values"]["debt"] == 2e9
    assert r["ownerCashInputs"]["values"]["one_off"] == 5e8


@pytest.mark.parametrize(
    "income,claim",
    [(84, "상승은 전년 레버리지에서 사라집니다"), (144, "레버리지로도 ROE가 개선")],
)
def test_return_diagnosis_is_sensitive_to_asset_productivity(income, claim):
    text = f"가상 기업. 금액은 억원, 주식 수는 만 주. 전년→올해 순이익 96→{income}, 평균 자기자본 600→420, 평균 총자산 1200→1500, 가중평균 주식 수 800→550. 자사주 매입 후 ROE·EPS와 저평가 여부."
    report = flow.test_financial_thesis.invoke({"question": text})
    assert claim in report["summary"][0]
    lines = " ".join(report["summary"])
    assert "ROA 8.00% →" in lines and "2.00배 → 3.57배" in lines
    assert "시장가격" in lines and "이자와 세금" in lines


@pytest.mark.parametrize(
    "assets,offset",
    [("1000→1250", "하락을 레버리지 상승"), ("1250→1000", "상승을 레버리지 하락")],
)
def test_unchanged_roe_only_addresses_identified_drivers(assets, offset):
    question = f"가상 기업. 금액은 억원, 주식 수는 만 주. 전년→올해 순이익 100→100, 평균 자기자본 500→500, 평균 총자산 {assets}, 가중평균 주식 수 500→700. ROE 정체 이유와 ROA를 분석해줘."
    result = flow.test_financial_thesis.invoke({"question": question})
    assert offset in result["summary"][0]
    for term in ("매입", "저평가", "FCF"):
        assert term not in str(result["notes"] + result["summary"])


def test_prior_cash_without_security_and_failed_attempt_uses_local_revision():
    from graph.agents.research_canvas_agent.nodes.turn_execution import _cash_patch

    source = "가상 사업. 금액은 억원. 영업현금 240에 일시적 운전자본 유입 40이 포함. 설비투자 80, 순부채 80, 주식 수 500만 주, 주가 20000원, WACC 10%, 영구히 성장률 0%."
    q = "순부채만 400억원으로 변경. 기존 가정 유지, 적정가와 추가 현금 3줄."
    prior = [source, "순부채를 50억원으로 수정", q]
    ctx = {"history": [{"role": "user", "text": t} for t in prior]}
    focus, _, report = flow.plan_context(q, ctx, [])
    assert focus == "revision" and report and len(report["brief"]) == 3
    assert "16,000.00" in report["brief"][0] and "20.00억원" in report["brief"][1]
    text = "순부채와 주당 가치, 일시 유입 제외 FCF"
    doc = {
        "blocks": [
            {"declaration": key, "id": key, "title": key} for key in ("a", "b", "c")
        ],
        "program": f'root = Col([a,b,c])\na = Table(["{text}"],[["old"]])\n$bdoc = {{}}\nb = RichTextEditor($bdoc,"memo")\nc = Card([Text("leave me")])',
        "state": {"$bdoc": {"text": text}},
    }
    patch = _cash_patch(doc, report)
    assert (
        patch["selectedIds"] == ["a", "b"]
        and "16,000.00" in str(patch["state"])
        and "16,000.00" in patch["program"]
    )
    assert "leave me" not in patch["program"]
    _, _, blocked = flow.plan_context(
        q, {"history": [{"role": "user", "text": "가상 예제 자료만"}]}, []
    )
    assert blocked and blocked.get("error")
