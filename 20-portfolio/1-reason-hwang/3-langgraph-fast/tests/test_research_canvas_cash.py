from types import SimpleNamespace

import pytest
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage

from domains.research_canvas import cash_flow as cash
from domains.research_canvas.sec_quarters import eps_comparison
from graph.agents.research_canvas_agent.nodes import deep_research, turn_execution
from graph.agents.research_canvas_agent.tools.research import cash_flow as tool


def company(symbol="XYZ"):
    rows = []
    for year in (2024, 2025):
        for start, end in [
            ("01-01", "03-31"),
            ("04-01", "06-30"),
            ("07-01", "09-30"),
            ("10-01", "12-31"),
        ]:
            fcf = 20 if year == 2024 else -4
            rows.append(
                {
                    "start": f"{year}-{start}",
                    "end": f"{year}-{end}",
                    "fcf": fcf,
                    "cfo": fcf + 10,
                    "capex": 10,
                    "sales": 100,
                    "sbc": 2,
                    "margin": fcf,
                    "links": ["https://www.sec.gov/"],
                    "filed": f"{year}-{end}",
                }
            )
    return {
        "symbol": symbol,
        "sector": "1234",
        "rows": rows,
        "shares": 10,
        "debt": 20,
        "short": 5,
        "cash": 8,
        "audit": {},
        "capex_tag": cash.TAGS["capex"][0],
        "stale": False,
        "link": "https://data.sec.gov/",
    }


def test_normalization_and_hurdle():
    c = company()
    models, notes = cash.scenarios(c, {"close": 30})
    assert len(models) == 4 and all(x["inputs"]["fcff"] == 80 for x in models[:3])
    assert all(x["inputs"]["net_debt"] == 17 and x["sensitivity"] for x in models)
    assert "역산은 불가능" in str(notes) and "요구 마진" in str(notes)
    assert not cash.scenarios({**c, "audit": {"cfo": "충돌"}}, None)[0]
    assert not cash.scenarios({**c, "stale": True}, None)[0]
    assert not cash.scenarios({**c, "rows": c["rows"][:-2] + c["rows"][-1:]}, None)[0]


def test_comparison_aligns_and_weights_by_sales():
    a, b = company(), company("OTHER")
    b["rows"][-1]["sales"] = 500
    table, lines = cash.compare([a, b])
    assert len(table) == 8 and "TTM FCF 마진 -2.00%" in str(lines)
    b["rows"].pop()
    table, _ = cash.compare([a, b])
    assert [r[1] for r in table[:4]] == [r[1] for r in table[4:]]


def test_inline_with_period_unit_scale_and_conflict():
    html = """<xbrli:context id="x"><xbrli:startDate>2025-01-01</xbrli:startDate><xbrli:endDate>2025-03-31</xbrli:endDate></xbrli:context>
    <xbrli:unit id="u"><xbrli:measure>iso4217:USD</xbrli:measure></xbrli:unit>
    <ix:nonFraction name="us-gaap:Test" contextRef="x" unitRef="u" scale="6">9</ix:nonFraction>"""
    row = {"start": "2025-01-01", "end": "2025-03-31", "val": 9e6}
    assert cash.verify_inline(html, {"Test": row})["Test"] == "일치"
    assert cash.verify_inline(html, {"Test": {**row, "val": 10}})["Test"] == "충돌"
    assert (
        cash.verify_inline(html, {"Test": {**row, "end": "2025-06-30"}})["Test"]
        == "미확인"
    )


def test_fiscal_eps_never_backsolves():
    annual = {
        "start": "2025-01-01",
        "end": "2025-12-31",
        "val": 10,
        "filed": "2026-01-28",
        "accn": "0000000001-26-000012",
    }
    rows = [
        {
            "periodStart": r["start"],
            "periodEnd": r["end"],
            "filed": r["filed"],
            "form": "10-Q",
            "unit": "USD/shares",
            "value": 2.49,
            "filingUrl": "https://www.sec.gov/",
        }
        for r in company()["rows"][-4:]
    ]
    assert "+0.04" in eps_comparison(annual, rows, "1")["notes"][0]
    assert "합산 보류" in eps_comparison(annual, rows[:-1], "1")["notes"][0]


def test_bridge_and_intent():
    assert not tool.intent("최근 4개 분기 매출")
    assert tool.intent("XYZ 연간 EPS와 분기합 검증") == "eps"
    result = tool.bridge(
        "가상 매출 300억원 영업현금흐름 33억원 설비투자 13억원 주식보상 4억원 FCF 24억원"
    )
    assert result is not None
    assert [r[1] for r in result["rows"][-2:]] == ["20", "4"]
    assert "중복" in str(result["notes"])


def test_retries_missing_source_only_and_scopes_cache():
    calls = []

    def fetch(key):
        calls.append(key)
        if key == "a" and len(calls) == 1 or key == "b":
            raise cash.ResearchCanvasDataError("unavailable")
        return key

    one = tool.fetcher()
    assert one(fetch, "a") == one(fetch, "a") == "a"
    with pytest.raises(cash.ResearchCanvasDataError):
        one(fetch, "b")
    assert tool.fetcher()(fetch, "a") == "a"
    assert calls == ["a", "a", "b", "a"]


@pytest.mark.asyncio
async def test_preserves_good_company_after_missing_peer_and_synthesis_timeout(
    monkeypatch,
):
    calls = []

    def load(symbol, *args):
        calls.append(symbol)
        if symbol == "BAD":
            raise cash.ResearchCanvasDataError("missing")
        return company(symbol)

    monkeypatch.setattr(tool, "load_company", load)

    async def fail(*args):
        raise TimeoutError

    guard = SimpleNamespace(observations={}, _emit_activity=lambda *args: None)
    message = await tool.run_plan(
        "XYZ와 BAD 및 XYZ 현금흐름 FCF 비교",
        None,
        SimpleNamespace(ainvoke=fail),
        tool.cash_tool(fail),
        guard,
        [],
    )
    assert calls == ["XYZ", "BAD"] and "BAD" in message.text
    report = guard.observations["cash"]["payload"]
    assert len(report["rows"]) == 4
    assert "Table(" in turn_execution._cash_patch({}, report)["program"]


def test_timeout_retains_dated_evidence_and_marks_pending():
    class Model(FakeMessagesListChatModel):
        def bind_tools(self, *args, **kwargs):
            return self

    events = []

    async def read(_):
        return {}

    flow = deep_research.prepare_research(
        Model(responses=[AIMessage(content="test")]),
        "분석",
        None,
        read,
        lambda *_: None,
        canvas={},
        writer=events.append,
    )
    assert isinstance(flow, deep_research.PreparedResearch)
    flow.dependencies.guard.observations["one"] = {
        "tool": "read",
        "payload": {"unit": "USD", "rows": [{"value": 42, "date": "2025-09-12"}]},
    }
    result = flow.fail(TimeoutError())
    assert result.observations["cash"]["payload"]["rows"][0][2] == "42"
    assert events[-1]["todos"][0]["status"] == "pending"


def test_reported_disposals_require_matching_release_and_period():
    from domains.research_canvas.flow_reconciliation import parse_bridge

    raw = """<table><tr><td>Trailing Twelve Months Ended December 31,</td></tr>
    <tr><td>(in millions) 2025 2024</td></tr>
    <tr><td>Net cash provided by operating activities 45 29</td></tr>
    <tr><td>Total purchases of property and equipment (51) (20)</td></tr>
    <tr><td>Proceeds from sale of property and equipment 4 1</td></tr>
    <tr><td>Free cash flow (2) 10</td></tr></table>"""
    periods = [("2025-12-31", 45, 51), ("2024-12-31", 29, 20)]
    assert len(parse_bridge(raw, "2025-12-31", periods)) == 2
    assert not parse_bridge(raw, "2025-09-30", periods)
    assert not parse_bridge(raw.replace("(2) 10", "(3) 10"), "2025-12-31", periods)


def test_yoy_cash_quality_and_optional_ai():
    c = company()
    for row in c["rows"]:
        row.update(inventory=1e6, payables=2e6, receivables=-1e6)
    notes = " ".join(cash.quality_notes(c))
    assert "재고 -4.00" in notes and "매입채무 8.00" in notes
    rows, analysis = cash.compare([c])
    assert "-24.00%p" in rows[0][-2]
    assert "AI" not in str(analysis)
    assert "AI" in str(cash.compare([c], ai=True)[1])
    _, scenario = cash.scenarios(c, {"close": 30})
    assert "내재 CAGR" in str(scenario) and "미확인 단기차입" not in str(scenario)


def test_common_close_for_both_eps_multiples():
    report = {
        "complete": True,
        "rows": [["", "", "", "2025-01-07", value] for value in [4, 1, 1, 1, 0.5]],
        "notes": [],
        "sources": [],
    }
    price = {
        "symbol": "XYZ",
        "currency": "USD",
        "auto_adjust": False,
        "bars": [{"time": "2025-01-10", "close": 70}],
    }
    tool.add_multiples(report, "XYZ", price, "2025-01-12")
    assert (
        "17.5000배" in str(report)
        and "20.0000배" in str(report)
        and "2.5000배 높습니다" in str(report)
    )
    with pytest.raises(ValueError):
        tool.add_multiples(report, "XYZ", {**price, "auto_adjust": True}, "2025-01-12")


def test_rank_prioritizes_same_sic_and_excludes_foreign(monkeypatch):
    monkeypatch.setattr(
        cash,
        "sec_symbols",
        lambda: [
            {"cik": str(i), "ticker": s} for i, s in enumerate(["ZZ", "YY", "XX"])
        ],
    )

    def fetch(fn, url):
        i = int(url[-6])
        return {
            "sic": ("1234", "1244", "1234")[i],
            "filings": {
                "recent": {
                    "form": ["20-F" if i == 0 else "10-Q"],
                    "filingDate": ["2025-01-01"],
                }
            },
        }

    assert cash.rank_peers(["ZZ", "YY", "XX"], company(), "2025-02-01", fetch) == [
        "XX",
        "YY",
    ]


def test_conclusion_and_year_over_year_changes_are_explicit():
    c = company()
    c["rows"][-1].update(cfo=6e6, capex=4e6, margin=-0.00001)
    c["rows"][-5].update(cfo=5e6, capex=6e6, margin=0)
    highlights = []
    rows, notes = cash.compare([c], ai=True, highlights=highlights)
    assert "AI" in highlights[0] and "반증" in highlights[0]
    delta = "전년 동기 대비 변화 · Δ영업현금 +1.00 USD 백만, Δ현금 설비투자 -2.00 USD 백만"
    assert delta in str(highlights) and delta in str(notes)
    assert "-0.00%" not in str(rows) + str(notes) + str(highlights)


def test_scenario_highlights_are_independent_of_detailed_notes():
    highlights = []
    models, notes = cash.scenarios(company(), {"close": 30, "time": "2025-01-10"}, highlights=highlights)
    notes.extend(["상세 근거" * 600])
    summary = " ".join(highlights)
    assert "기준 가치" in highlights[0] and "2025-01-10" in highlights[0]
    assert "정상화" in summary and "내재 CAGR" in summary and "상세 근거" not in summary
    assert all(f"{model['rows'][0]['value']:.2f}" in summary for model in models)


def test_peer_digest_preserves_proxy_scope_without_quarterly_detail():
    peer = company("PEER")
    peer["capex_tag"] = "PaymentsToAcquireProductiveAssets"
    highlights = []
    cash.compare([company(), peer], highlights=highlights, peer_only=True)
    summary = " ".join(highlights)
    assert "PEER" in summary and "대용치" in summary and "사업 구성" in summary
    assert "TTM FCF 마진" in summary and "Δ영업현금" not in summary


def test_delayed_recovery_matches_independent_cash_flows_and_edits():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from server.research_canvas.router import router

    c = company()
    models, details = cash.scenarios(c, {"close": 30})
    # Independent five-year estimate from the observed -4% to +20% margin.
    forecast = sum(400 * 1.05**year * (-0.04 + 0.048 * year) / 1.1**year for year in range(1, 6))
    terminal = 400 * 1.05**5 * 0.20 * 1.02 / 0.08 / 1.1**5
    recovery = models[-1]
    assert recovery["rows"][0]["perShare"] == pytest.approx((forecast + terminal - 17) / 10)
    assert recovery["rows"][0]["perShare"] < models[1]["rows"][0]["perShare"]
    assert "0.80%" in str(details) and "설명할 5년 차" in str(details)
    implied = float(recovery["table"][-1][1])
    patch = turn_execution._valuation_patch({}, {
        "scenario": {"tool": "calculate_valuation", "payload": recovery}
    })
    assert patch is not None
    assert "매출 성장률" in patch["program"] and "예측 마지막 해 FCF 마진" in patch["program"]
    assert 'Query("research_canvas_valuation"' in patch["program"] and 'Button("재계산"' in patch["program"]

    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as client:
        inputs = recovery["inputs"]
        edited = client.get("/valuation", params={**inputs, "target_margin_pct": implied})
        assert edited.status_code == 200
        assert edited.json()["rows"][0]["perShare"] == pytest.approx(30, abs=0.01)
        invalid = client.get("/valuation", params={**inputs, "discount_pct": 2})
        assert invalid.json()["rows"] == []


def test_recovery_requires_observed_prior_cash_and_prior_revenue():
    c = company()
    c["rows"][3]["sales"] = None
    models, details = cash.scenarios(c, None)
    assert len(models) == 3 and "지연 회복 계산을 보류" in str(details)
    models, details = cash.scenarios({**c, "rows": c["rows"][-4:]}, None)
    assert not models and "양수 FCF 미확인" in str(details) and "마진 -4.00%" in str(details)


@pytest.mark.asyncio
async def test_comparison_preserves_complete_common_periods_on_summary_failure(monkeypatch):
    monkeypatch.setattr(tool, "load_company", lambda symbol, *_: company(symbol))
    calls = []

    async def fail_summary(*_):
        calls.append("summary")
        raise TimeoutError

    guard = SimpleNamespace(observations={}, _emit_activity=lambda *_: None)
    message = await tool.run_plan(
        "XYZ와 OTHER의 최근 4분기 FCF 및 AI 투자 영향 비교",
        None, SimpleNamespace(ainvoke=fail_summary), tool.cash_tool(fail_summary), guard, [],
    )
    report = guard.observations["cash"]["payload"]
    assert calls == ["summary"]
    assert "XYZ" in message.text and "OTHER" in message.text
    assert len(report["rows"]) == 8 and all(row[-1] for row in report["rows"])
    assert "추가 해석 실패" in str(report["notes"])
    assert "Table(" in turn_execution._cash_patch({}, report)["program"]


@pytest.mark.asyncio
async def test_eps_source_rows_survive_unavailable_price(monkeypatch):
    report = {
        "complete": True,
        "headers": ["단위", "기간", "양식", "제출일", "EPS", "근거"],
        "rows": [
            ["USD/주", "연간", "10-K", "2026-01-31", 8, ["https://www.sec.gov/Archives/edgar/data/1/"]]
        ],
        "notes": ["과거 분기와 연간 희석 EPS 확인."],
        "sources": [],
    }
    monkeypatch.setattr(tool, "reconcile_eps", lambda symbol, year: report)

    async def unavailable(*_):
        raise TimeoutError

    guard = SimpleNamespace(observations={}, _emit_activity=lambda *_: None)
    message = await tool.run_plan(
        "XYZ 연간 EPS와 분기합 검증 및 TTM PER 비교",
        None, SimpleNamespace(ainvoke=unavailable), tool.cash_tool(unavailable), guard,
        [], read=unavailable,
    )
    assert "PER 비교 보류" in message.text
    saved = guard.observations["cash"]["payload"]
    assert len(saved["rows"]) == 1
    assert "https://www.sec.gov/Archives/edgar/data/1/" in turn_execution._cash_patch({}, saved)["program"]


def test_recover_conflicted_sales_only_when_independent_filing_agrees(monkeypatch):
    cik, accession = "0000001001", "0000001001-25-000001"
    quarter = ("2025-04-01", "2025-06-30")
    first = ("2025-01-01", "2025-03-31")
    half = ("2025-01-01", "2025-06-30")
    filed = "2025-07-15"

    def tag(rows):
        return {"units": {"USD": [
            {"start": start, "end": end, "val": value, "accn": accession, "form": "10-Q", "filed": filed}
            for (start, end), value in rows
        ]}}

    revenue_tag = cash.TAGS["sales"][0]
    facts = {
        revenue_tag: tag([(first, 70), (half, 159), (quarter, 90)]),
        cash.TAGS["cfo"][0]: tag([(first, 20), (half, 49)]),
        cash.TAGS["capex"][0]: tag([(first, 10), (half, 27)]),
    }
    info = {"filings": {"recent": {
        "accessionNumber": [accession], "primaryDocument": ["report.htm"],
        "reportDate": [quarter[1]], "form": ["10-Q"], "filingDate": [filed],
    }}}
    raw = f"""<xbrli:context id="q"><xbrli:startDate>{quarter[0]}</xbrli:startDate>
    <xbrli:endDate>{quarter[1]}</xbrli:endDate></xbrli:context>
    <xbrli:unit id="u"><xbrli:measure>iso4217:USD</xbrli:measure></xbrli:unit>
    <ix:nonFraction name="us-gaap:{revenue_tag}" contextRef="q" unitRef="u">90</ix:nonFraction>"""
    monkeypatch.setattr(cash, "sec_symbols", lambda: [{"ticker": "XYZ", "cik": cik}])

    def fetch(verified, url, **_):
        if "/submissions/" in url:
            return info
        if "/companyfacts/" in url:
            return {"facts": {"us-gaap": facts}}
        if url.endswith("/report.htm"):
            return raw if verified else raw.replace(">90<", ">91<")
        raise AssertionError(url)

    confirmed = cash.load_company("XYZ", "2025-08-01", lambda _, url, **k: fetch(True, url, **k))
    rejected = cash.load_company("XYZ", "2025-08-01", lambda _, url, **k: fetch(False, url, **k))
    assert confirmed["rows"][-1]["sales"] == 90
    assert confirmed["rows"][-1]["margin"] == pytest.approx(100 * (29 - 17) / 90)
    assert "원문에서 독립 분기" in str(confirmed["reconciliation"])
    assert rejected["rows"][-1]["sales"] is None and rejected["rows"][-1]["margin"] is None
