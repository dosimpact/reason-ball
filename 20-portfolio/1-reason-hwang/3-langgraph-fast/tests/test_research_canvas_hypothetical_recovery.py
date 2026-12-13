from types import SimpleNamespace

import pytest

from graph.agents.research_canvas_agent.nodes.turn_execution import (
    _cash_patch,
    _valuation_patch,
)
from graph.agents.research_canvas_agent.tools.research.cash_flow import intent, run_plan
from graph.agents.research_canvas_agent.tools.research.hypothetical_recovery import (
    compare_recovery,
)

_PROMPT = (
    "가상의 유통기업을 가정한다. 모든 금액은 백만 달러, 주식 수는 백만 주다. "
    "최근 12개월 매출 36,157, FCF -412, 직전 비교연도 FCF 1,262, 순부채 -3,802, "
    "주식 수 1,795, 기준 주가 17.34달러다. FCF를 FCFF의 대용치로 놓고 매출은 매년 5%씩 "
    "5년간 성장, WACC 10%, 영구성장률 2%, 연말 할인으로 DCF 해줘. "
    "① 즉시 회복안은 시점 0에 마진을 1,262/36,157로 회복해 유지, "
    "② 지연안은 시점 0의 -412/36,157에서 같은 목표 마진까지 5년간 매년 같은 %p만큼 회복한다. "
    "두 안의 연도별 현금흐름과 주당가치, 지연안에서 주가를 설명하는 5년차 마진, "
    "가설을 반증할 다음 실적 지표를 표로 보여줘."
)
_ALT = (
    "가정: 금액 단위 백만 USD, 주식수 단위 백만 주. TTM 매출 1000, 현재 FCF -50, "
    "전년 FCF 80, 순부채 10, 주식수 50, 주가 12 USD. FCF=FCFF, 매출 연 4%, "
    "4년간 성장, 할인율 9%, 영구 성장률 2%, 연말 할인. 즉시 정상화는 목표 마진 8% 유지, "
    "지연 회복은 현재 마진 -5%에서 4년간 목표까지 선형 회복. DCF와 역산 비교."
)


@pytest.mark.asyncio
async def test_no_model_and_stages_hypothetical_table_and_value_paths():
    async def fail(*_args, **_kwargs):
        raise AssertionError(
            "hypothetical assumptions require no outside lookup or model"
        )

    guard = SimpleNamespace(observations={})
    assert intent(_PROMPT) == "hypothetical_recovery"
    result = await run_plan(
        _PROMPT,
        None,
        SimpleNamespace(ainvoke=fail),
        SimpleNamespace(ainvoke=fail),
        guard,
        [],
        read=fail,
    )
    payload = guard.observations["cash"]["payload"]
    assert payload["status"] == "ready" and not payload["sources"]
    first, second = payload["models"]
    assert first["rows"][0]["perShare"] == pytest.approx(12.285902, abs=1e-6)
    assert second["rows"][0]["perShare"] == pytest.approx(10.584607, abs=1e-6)
    assert "6.14402%" in result.text and "다음 실적 점검" in result.text
    assert second["inputs"]["target_margin_pct"] == pytest.approx(100 * 1262 / 36157)
    assert payload["rows"][0][0] == "시점 0 · 할인 제외"
    assert [float(row[5].replace(",", "")) for row in payload["rows"]] == [
        -412.0,
        -81.06,
        284.0,
        685.78,
        1127.02,
        1610.67,
    ]
    panel = _cash_patch({}, payload)
    assert all(
        t in panel["program"] for t in ("Table(", "백만 달러", "사용자 입력·계산")
    )
    valuation = _valuation_patch({}, guard.observations)
    assert valuation is not None
    assert valuation["program"].count('Query("research_canvas_valuation"') == 2


def test_scaled_explicit_margin_variant():
    report = compare_recovery(
        _ALT.replace("백만 USD", "억원").replace("12 USD", "12000원")
    )
    assert report["status"] == "ready"
    a, b = report["models"]
    assert b["inputs"]["currency"] == "KRW" and b["inputs"]["revenue"] == 1e11
    assert a["inputs"]["starting_margin_pct"] == 8
    assert b["inputs"]["starting_margin_pct"] == -5
    assert report["headers"][1] == "매출 (억 원)"
    assert len(report["rows"]) == 5


def test_explicit_prior_sales_denominator_allowed_and_reported():
    q = _PROMPT.replace(
        "FCF 1,262, 순부채", "FCF 1,262, 직전 비교연도 매출 33,664, 순부채"
    )
    report = compare_recovery(q.replace("1,262/36,157", "1,262/33,664"))
    assert report["status"] == "ready"
    assert report["models"][1]["inputs"]["target_margin_pct"] == pytest.approx(
        100 * 1262 / 33664
    )
    assert any("매출 33,664" in line for line in report["notes"])


@pytest.mark.parametrize(
    ("old", "changed", "reason"),
    [
        ("모든 금액은 백만 달러,", "", "금액 단위"),
        ("17.34달러", "17.34원", "통화"),
        ("매년 5%씩", "매년 5%씩 또는 매출 연 9%로", "매출 성장률"),
        ("1,262/36,157", "1,262/33,664", "산식"),
        ("-412/36,157", "-411/36,157", "산식"),
        ("WACC 10%", "WACC 2%", "영구성장률"),
        ("연말 할인", "연초 할인", "연말 할인"),
        ("같은 목표 마진", "목표 마진 9%", "목표 마진"),
        ("같은 목표 마진까지 5년간", "같은 목표 마진까지 4년간", "회복 기간"),
    ],
)
def test_ambiguous_inputs_or_nonconvergent_values_are_refused(old, changed, reason):
    error = compare_recovery(_PROMPT.replace(old, changed))
    assert error["status"] == "invalid", error
    assert reason in error["error"] and not error.get("rows")
