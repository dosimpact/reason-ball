import re
from types import SimpleNamespace

import pytest

from graph.primary_graphs.research_canvas_agent import verified_observations
from graph.primary_graphs.research_canvas_agent.workflow import PanelPlan, build_research_canvas_agent


async def valid(_program):
    return []


@pytest.mark.asyncio
async def test_notebook_uses_signed_fed_contributions_from_the_displayed_observation(monkeypatch):
    async def observe(arguments):
        assert arguments == {"lookback_weeks": 13}
        return {
            "status": "ready",
            "unit": "Billions of USD",
            "rows": [{"date": "2025-04-09", "순유동성": 4.75}],
            "changes": [{"date": "2025-04-09", "Fed": 2, "TGA": -3, "RRP": 1.75, "순유동성 변화": 0.75}],
            "contributionFields": {"changes": {"components": ["Fed", "TGA", "RRP"], "total": "순유동성 변화"}},
            "horizons": [{"기간": "13주", "시작일": "2025-01-08", "종료일": "2025-04-09",
                          "Fed 기여": 2, "TGA 기여": -3, "RRP 기여": 1.75, "순유동성 변화": 0.75}],
        }

    monkeypatch.setattr(verified_observations, "calculate_usd_net_liquidity",
                        SimpleNamespace(name="calculate_usd_net_liquidity", ainvoke=observe))
    graph = build_research_canvas_agent(validator=valid)
    events = [
        event async for event in graph.astream(
            {"question": "최근 13주의 연준 순유동성 변화를 보여 주고 어떤 항목이 변화에 가장 크게 기여했는지 비교해 주세요."},
            stream_mode="custom",
        )
    ]
    answer = next(event["message"] for event in events if event["type"] == "answer")
    assert "TGA 기여(-3.000십억 USD)" in answer
    assert "+0.750십억 USD" in answer
    programs = [event["program"] for event in events if event["type"] == "patch"]
    assert any("연준 순유동성 누적 기여" in program and '["13주"' in program for program in programs)


@pytest.mark.asyncio
async def test_cftc_single_comparison_preserves_all_metals_and_report_sign(monkeypatch):
    async def observe(arguments):
        assert arguments["weeks"] == 4
        metal = arguments["metal"]
        change = -25 if metal == "copper" else 20
        fields = list(verified_observations.CATEGORIES)
        return {
            "status": "ready", "unit": "contracts", "asOf": "2025-04-08",
            "rows": [{"date": "2025-04-01", **dict.fromkeys(fields, 120)},
                     {"date": "2025-04-08", **dict.fromkeys(fields, 120 + change)}],
            "changes": [{"category": name, "변화": change} for name in fields],
        }

    monkeypatch.setattr(verified_observations, "futures_positioning",
                        SimpleNamespace(name="futures_positioning", ainvoke=observe))
    question = "CFTC 보고서에서 금·은·구리 선물의 최근 4주 순포지션과 참여자별 전주 대비 변화를 보여줘."
    assert verified_observations.verified_observation_request(question + " 금과 은은 월평균으로 바꿔줘.") is None
    graph = build_research_canvas_agent(validator=valid)
    events = [event async for event in graph.astream({"question": question}, stream_mode="custom")]
    answer = next(event["message"] for event in events if event["type"] == "answer")
    assert "구리(2025-04-01~2025-04-08 2개 보고일, 최근 Managed Money 순포지션 전주 대비 -25계약)" in answer
    program, = [event["program"] for event in events if event["type"] == "patch"]
    assert 'Query("research_canvas_positions"' in program
    assert re.findall(r'"value"\s*:\s*"([^"]+)"', program) == ["gold", "silver", "copper"]
    assert "롱 계약 − 숏 계약" in program


def test_annual_drawdown_plan_has_uncapped_table_and_separate_percentage_rank():
    question = "코스피의 연도별 최대낙폭과 하락폭이 가장 컸던 10개 연도의 고점·저점을 표로 보여줘."
    kind = verified_observations.verified_observation_request(question)
    assert kind == "drawdowns"

    top = {"year": 1997, "period": "1997", "drawdownPct": -55, "points": 440,
           "peakDate": "1997-01-08", "peakHigh": 800, "troughDate": "1997-11-10", "troughLow": 360}
    larger_point_loss = {"year": 2025, "period": "2025", "drawdownPct": -40, "points": 1200}
    observations = {"kospi": {"payload": {
        "status": "ready", "asOf": "2025-08-13", "firstDate": "1997-01-08",
        "rows": [top, larger_point_loss], "top": [top, larger_point_loss],
    }}}
    annual, ranked = verified_observations.verified_observation_views(kind, observations, PanelPlan)
    assert annual.plot == "table" and annual.limit is None
    assert ranked.plot == "ranking" and ranked.limit == 10
    assert ranked.value_fields[0] == "drawdownPct"
    summary = verified_observations.verified_observation_summary(kind, observations)
    assert "2개 연도" in summary
    assert "1997 -55.00%" in summary


@pytest.mark.asyncio
async def test_inflation_monitor_reads_all_series_once_and_builds_one_rate_control(monkeypatch):
    async def observe(arguments):
        series = ["CPIAUCSL", "CPILFESL", "PCEPI", "PCEPILFE"]
        assert arguments == {"series_ids": series, "months": 36}
        return {
            "status": "ready",
            "latest": [{"seriesId": code, "title": code, "date": "2025-04-01",
                        "yearOverYear": 3.9, "monthOverMonth": 0.2} for code in series],
            "rows": [{"date": "2025-04", **dict.fromkeys(series, 3.9)}],
            "changes": [{"date": "2025-04", **dict.fromkeys(series, 0.2)}],
            "sources": [{"id": code, "url": f"https://fred.stlouisfed.org/series/{code}"} for code in series],
        }

    monkeypatch.setattr(verified_observations, "calculate_monthly_index_changes",
                        SimpleNamespace(name="calculate_monthly_index_changes", ainvoke=observe))
    question = ("미국 물가 모니터를 만들어줘. CPI·근원 CPI·PCE·근원 PCE의 최근 발표와 "
                "3년 추이를 전년동월비와 전월비로 바꿔 보고 싶어.")
    graph = build_research_canvas_agent(validator=valid)
    events = [event async for event in graph.astream({"question": question}, stream_mode="custom")]
    program, = [event["program"] for event in events if event["type"] == "patch"]
    assert program.count("SegmentedControl(") == 1
    assert 'Title(' in program and '"3.90%"' in program and '"0.20%"' in program
    assert program.count('Chart("line"') == 2


@pytest.mark.asyncio
async def test_fred_us_policy_rate_uses_observed_monthly_effective_rate():
    reads = []

    async def read(query):
        reads.append(query.series)
        return {
            "series": "FEDFUNDS", "frequency": "monthly", "source": "FRED", "unit": "Percent",
            "rows": [{"date": "2025-04-01", "value": 4.33}],
        }

    graph = build_research_canvas_agent(reader=read, validator=valid)
    question = "FRED 미국 기준금리 추이를 보여줘"
    events = [event async for event in graph.astream({"question": question}, stream_mode="custom")]
    assert reads == ["FEDFUNDS"]
    program, = [event["program"] for event in events if event["type"] == "patch"]
    assert 'Query("research_canvas_fred"' in program
    assert "FinancialSeriesChart(" in program
    answer = next(event["message"] for event in events if event["type"] == "answer")
    assert "2025-04-01 월평균 유효 연방기금금리는 4.33%" in answer
    assert "정책 목표 범위는 별도로 발표" in answer


@pytest.mark.asyncio
async def test_inflation_expectations_have_separate_rates_and_probability_series():
    async def read(query):
        values = [0.991, 0.99999999] if query.series == "STLPPM" else [2.1, 2.2]
        return {
            "series": query.series, "source": "FRED",
            "rows": [{"date": date, "value": value}
                     for date, value in zip(["2025-04-01", "2025-05-01"], values, strict=True)],
        }

    graph = build_research_canvas_agent(reader=read, validator=valid)
    question = "시장이 보는 기대인플레이션과 앞으로 PCE 상승률이 2.5%를 넘을 확률은 최근 어떻게 움직였어?"
    events = [event async for event in graph.astream({"question": question}, stream_mode="custom")]
    programs = [event["program"] for event in events if event["type"] == "patch"]
    assert len(programs) == 2
    for series, program in zip(("T10YIE", "STLPPM"), programs, strict=True):
        assert 'Query("research_canvas_fred"' in program and series in program
    answer = next(event["message"] for event in events if event["type"] == "answer")
    assert "2025-05-01 2.20%" in answer
    assert "2025-05-01 0.99999999 (0–1)" in answer
    assert "향후 12개월" in answer


@pytest.mark.parametrize(("question", "kind", "series"), [
    ("FRED의 WTI 현물 가격(DCOILWTICO)을 선 그래프로 보여주고 관측일과 배럴당 달러 단위를 표시해 줘.",
     "wti", "DCOILWTICO"),
    ("FRED의 VIX 지수(VIXCLS)를 관측일별 선 그래프로 보여줘.", "vix", "VIXCLS"),
])
def test_explicit_fred_chart_requests_route_by_exact_series(question, kind, series):
    assert verified_observations.verified_observation_request(question) == kind
    assert list(verified_observations.FRED_CHART_SERIES[kind]) == [series]
