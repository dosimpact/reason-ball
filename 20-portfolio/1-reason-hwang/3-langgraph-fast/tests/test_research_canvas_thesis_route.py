import pytest

from graph.agents.research_canvas_agent.nodes import turn_execution as turn
from graph.agents.research_canvas_agent.tools.research import cash_flow as flow
from graph.agents.research_canvas_agent.tools.research.thesis import audit, revise
from domains.research_canvas.valuation import ValuationRequest, value_scenario


def test_audit_before_repricing():
    row = dict(
        start="2025-04-01",
        end="2025-06-30",
        filed="2025-08-01",
        links=["https://www.sec.gov/Archives/test"],
        sales=200,
        cfo=14,
        capex=8,
        margin=9,
        fcf=18,
    )
    issuer = dict(rows=[row], symbol="SAMPLE")
    fixed, notes = audit(issuer, "SAMPLE", "2025-08-20")
    assert notes and fixed["rows"][0]["margin"] == 3 and fixed["rows"][0]["fcf"] == 6
    for change in [
        dict(filed="2025-08-21"),
        dict(links=["https://www.sec.gov.fake.org"]),
        dict(cfo=float("nan")),
    ]:
        with pytest.raises(ValueError):
            audit(dict(issuer, rows=[dict(row, **change)]), "SAMPLE", "2025-08-20")


def test_revise_saved_effective_value_and_price_flip():
    args = ValuationRequest(
        method="fcff_dcf",
        fcff=90,
        discount_pct=9,
        terminal_growth_pct=2,
        growth_pct=4,
        shares=100,
        price=12,
        net_debt=0,
    )
    initial: dict = dict(
        value_scenario(args),
        title="기준 · FCFF",
        inputs=args.model_dump(exclude_none=True),
        source="가정",
    )
    patch = turn._valuation_patch(
        {}, {"case": {"tool": "calculate_valuation", "payload": initial}}
    )
    assert patch
    name = patch["blocks"][0]["statement"]
    models = turn._existing_valuations(
        turn.statements(patch["program"]), {"$" + name + "_growth_pct": "6"}, named=True
    )
    report = revise("기준안의 WACC를 14%로 바꾸면?", models)
    assert report
    new = report["models"][0]
    assert new["inputs"]["growth_pct"] == 6
    assert initial["rows"][0]["value"] > 12 > new["rows"][0]["value"]
    assert report["rows"][0][3] == new["comparison"] != initial["comparison"]
    assert "error" in revise("WACC를 2%로 바꾸면?", models)
    assert "error" in revise("할인율 9%, 할인율 11%", models)
    assert not revise("10%p 높이면?", models)


def test_local_only_and_anchor():
    question = (
        "가상 회사. 영업현금 90억원, 설비투자 65억원, 자사주 매입 40억원. 환원 여력은?"
    )
    canvas = {
        "newCanvas": False,
        "history": [
            {"role": "user", "text": question},
            {"role": "assistant", "text": "영업현금 15억원"},
        ],
    }
    assert flow.plan_context("영업현금을 150억원으로 바꾸면?", canvas, [])[0:2] == (
        "hypothesis",
        question,
    )
    assert flow.intent(question) == "hypothesis"
    assert flow.intent("가상 RIM ROE 10% 순이익 10억원") is None
    assert (
        flow.intent("외부 조회 없이 영업현금 10억원과 자사주 3억원 비교")
        == "hypothesis"
    )


def test_adjusted_perpetuity_and_residual():
    question = "가상 기업. 영업현금 180억원, 현금 설비투자 80억원, SBC 25억원, 조정 FCF 135억원. 시장 EV 1500억원, WACC 10%, 영구성장률 2%. 저평가 가설 반증."
    assert flow.intent(question) == "bridge"
    report = flow.bridge(question)
    assert report
    answer = " ".join(report["notes"])
    assert "표준 기준 고평가" in answer and "조정 기준 저평가" in answer
    assert "잔차 10" in answer and "+35.00%" in answer and "이중 계상" in answer
    for changed in (question.replace("10%", "2%"), question.replace("시장 EV", "시총")):
        blocked = flow.bridge(changed)
        assert blocked and "보류" in blocked["notes"][0]


def test_debt_scope_is_from_the_balance_sheet():
    from domains.research_canvas.debt_basis import reconcile_debt

    day = "2025-06-30"
    tags = {"LongTermDebt": 300, "LongTermDebtCurrent": 25}

    def filing(items):
        prefix = f'<xbrli:context id="date"><xbrli:instant>{day}</xbrli:instant></xbrli:context><xbrli:unit id="cash">iso4217:USD</xbrli:unit>'
        rows = "".join(
            f'<tr><td><ix:nonfraction name="us-gaap:{tag}" contextref="date" unitref="cash">{n}</ix:nonfraction></td></tr>'
            for tag, n in items
        )
        return prefix + "<table>" + rows + "</table>"

    items = [
        ("LongTermDebtCurrent", 25),
        ("LiabilitiesCurrent", 250),
        ("LongTermDebt", 300),
        ("Liabilities", 600),
    ]
    assert reconcile_debt(tags.get, day, lambda: filing(items))[0] == 325
    assert reconcile_debt(tags.get, day, lambda: filing(items[::-1]))[0] is None
    tags["LongTermDebtNoncurrent"] = 275
    assert reconcile_debt(tags.get, day, lambda: "")[0] == 300
    tags["LongTermDebtNoncurrent"] = 250
    assert reconcile_debt(tags.get, day, lambda: "")[0] is None


def test_reported_fcf_not_second_issuer():
    assert (
        flow.intent(
            "가상 기업의 매출 910억원, OCF 71억원, CapEx 39억원, SBC 3억원. 회사 발표 FCF 41억원."
        )
        == "bridge"
    )
