import re
from types import SimpleNamespace

import pytest

from domains.research_canvas.data import ResearchCanvasDataError
from graph.agents.research_canvas_agent.schemas import PanelPlan
from graph.agents.research_canvas_agent.tools.research import (
    verified_observations,
)
from graph.agents.research_canvas_agent.workflow import (
    build_research_canvas_agent,
)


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
async def test_fred_us_policy_rate_pairs_bounds_separately_from_daily_effective():
    reads = []

    async def read(query):
        reads.append(query.series)
        series = {"DFEDTARL": [4.25, 4], "DFEDTARU": [4.5, 4.25], "DFF": [4.33]}
        return {
            "series": query.series, "frequency": "daily", "source": "FRED", "unit": "Percent",
            "rows": [{"date": f"2025-04-0{i}", "value": v} for i, v in enumerate(series[query.series], 1)],
        }

    graph = build_research_canvas_agent(reader=read, validator=valid)
    events = [event async for event in graph.astream(
        {"question": "FRED 미국 기준금리 추이를 보여줘"}, stream_mode="custom")]
    assert set(reads) == {"DFEDTARL", "DFEDTARU", "DFF"}
    programs = [event["program"] for event in events if event["type"] == "patch"]
    assert len(programs) == 3 and all('Chart("line",' in p and "ResearchCanvasData" in p for p in programs)
    answer = next(event["message"] for event in events if event["type"] == "answer")
    assert "2025-04-02" in answer and "4.00~4.25%" in answer and "-0.25%p" in answer
    assert "2025-04-01 실효 연방기금금리(DFF)는 4.33%" in answer
    assert "같은 날 목표 범위 안" in answer and "https://fred.stlouisfed.org/series/DFEDTARU" in answer


def test_policy_rate_does_not_join_mismatched_dates():
    answer = verified_observations.verified_fred_summary("policy_rate", {
        "DFEDTARL": {"rows": [{"date": "2025-05-01", "value": 4}]},
        "DFEDTARU": {"rows": [{"date": "2025-05-02", "value": 5}]},
    })
    assert "표시할 수 없습니다" in answer and "4.00~5.00" not in answer


@pytest.mark.asyncio
@pytest.mark.parametrize("first_probability_error", [None, 503])
async def test_inflation_expectations_have_separate_rates_and_probability_series(first_probability_error):
    reads = []

    async def read(query):
        if query.series == "STLPPM" and first_probability_error and query.series not in reads:
            reads.append(query.series)
            raise ResearchCanvasDataError("일시적인 조회 실패", first_probability_error)
        reads.append(query.series)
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
        assert 'Chart("line",[' in program and series in program
        assert 'Query(' not in program
        assert ('99.999999' if series == "STLPPM" else '2.2') in program
    answer = next(event["message"] for event in events if event["type"] == "answer")
    assert "2025-05-01 2.20%" in answer
    assert "2025-05-01 100.000%" in answer
    assert "향후 12개월" in answer
    assert "전체 PCE" in answer and "근원 PCE 설문" in answer
    assert "확률을 직접 비교할 수 없습니다" in answer
    assert "10년 CPI 시장 지표" in programs[0]
    assert "월별 세인트루이스 연은 모형 추정치" in programs[1]
    assert reads.count("T10YIE") == 1
    assert reads.count("STLPPM") == (2 if first_probability_error else 1)
    assert "불러오지 못" not in answer


@pytest.mark.asyncio
@pytest.mark.parametrize(("status", "attempts"), [(404, 1), (503, 2)])
async def test_inflation_expectations_describe_failed_probability_read_as_turn_time(status, attempts):
    probability_attempts = 0

    async def read(query):
        nonlocal probability_attempts
        if query.series == "STLPPM":
            probability_attempts += 1
            raise ResearchCanvasDataError("확률 계열 조회 실패", status)
        return {"rows": [{"date": "2025-05-01", "value": 2.2}]}

    graph = build_research_canvas_agent(reader=read, validator=valid)
    question = "시장이 보는 기대인플레이션과 앞으로 PCE 상승률이 2.5%를 넘을 확률은 최근 어떻게 움직였어?"
    events = [event async for event in graph.astream({"question": question}, stream_mode="custom")]
    assert probability_attempts == attempts
    answer = next(event["message"] for event in events if event["type"] == "answer")
    assert "2025-05-01 2.20%" in answer
    assert "답변 생성 시점에 향후 12개월 PCE 상승률 2.5% 초과 확률(STLPPM) 관측값을 불러오지 못했습니다." in answer
    assert "답변 생성 시점에는 자료를 불러오지 못했어요. 해당 패널에서 다시 조회할 수 있어요." in answer
    assert "현재 자료를 불러오지 못했어요" not in answer
    assert any('Query("research_canvas_fred"' in event["program"] and "STLPPM" in event["program"]
               for event in events if event["type"] == "patch")


@pytest.mark.asyncio
async def test_cost_pass_through_compares_real_series_in_matching_months():
    series_codes = ["DCOILWTICO", "PPIFIS", "PPCDFSA066MSFRBPHI", "PRCDFSA066MSFRBPHI",
                    "CUSR0000SAC", "CUSR0000SAS", "CES0500000003"]
    reads = []

    async def read(query):
        code = query.series
        reads.append(code)
        if code == "DCOILWTICO":
            rows = [{"date": "2025-03-11", "value": 72}, {"date": "2025-04-02", "value": 70},
                    {"date": "2025-04-28", "value": 60}, {"date": "2025-05-02", "value": 62}]
        elif code == "CUSR0000SAC":
            rows = [{"date": "2025-03-01", "value": 12}, {"date": "2025-04-01", "value": 11}]
        else:
            rows = [{"date": "2024-03-01", "value": 10}, {"date": "2024-04-01", "value": 10},
                    {"date": "2025-03-01", "value": 12}, {"date": "2025-04-01", "value": 11}]
        return {"series": code, "source": "FRED", "rows": rows}

    graph = build_research_canvas_agent(reader=read, validator=valid)
    question = ("미국에서 원가 상승이 소비자 가격과 임금까지 번졌어? "
                "원유·생산자 가격, 기업의 가격 설문, 상품·서비스 물가와 임금을 비교해줘.")
    events = [event async for event in graph.astream({"question": question}, stream_mode="custom")]
    assert reads == series_codes
    programs = [event["program"] for event in events if event["type"] == "patch"]
    summary, *charts = programs
    assert "2025-04 공통 관측월" in summary
    assert "WTI 현물 65.00 USD/배럴 (전월 대비 -7.00 USD/배럴)" in summary
    assert "최종수요 PPI 전년동월비 +10.00% (전월 대비 -10.00%p, 둔화)" in summary
    assert "제조업 수취가격 설문 11.00p" in summary
    assert "상품 CPI 전월비 -8.33% (전년 동월 자료 없음)" in summary
    assert "전가의 인과나 전가율을 판단할 수 없습니다" in summary
    answer = next(event["message"] for event in events if event["type"] == "answer")
    assert "일별 WTI는 월 관측일 평균" in answer
    assert "지역 제조업 설문은 0 기준 확산지수" in answer
    assert "기준 기간이 달라 크기를 직접 비교할 수 없습니다" in answer
    assert len(charts) == len(series_codes)
    for series, program in zip(series_codes, charts, strict=True):
        assert 'Query("research_canvas_fred"' in program and series in program
        assert 'Chart("line",' in program


def test_cost_pass_through_discloses_unavailable_source():
    summary = verified_observations.verified_fred_summary("cost_pass_through", {
        "DCOILWTICO": {"rows": [{"date": "2025-04-01", "value": 65}]},
        "PPIFIS": {"error": "실패"},
    })
    assert "조회하지 못한 계열: 최종수요 PPI" in summary
    assert "전가의 인과나 전가율을 판단할 수 없습니다" in summary


def test_cost_pass_through_matches_scope_instead_of_fixed_prompt():
    question = "미국 원가 전가를 보고 싶어요. 기업 가격 설문, 서비스와 재화 CPI, 임금, 유가와 PPI를 비교해 주세요."
    recognize = verified_observations.verified_observation_request
    assert recognize(question) == "cost_pass_through"
    assert recognize(question + " 최근 6개월만 보여주세요.") is None
    assert recognize("미국 유가와 PPI가 임금에 미치는 영향을 알려줘.") is None


@pytest.mark.parametrize(("question", "kind", "series"), [
    ("FRED의 WTI 현물 가격(DCOILWTICO)을 선 그래프로 보여주고 관측일과 배럴당 달러 단위를 표시해 줘.",
     "wti", "DCOILWTICO"),
    ("FRED의 VIX 지수(VIXCLS)를 관측일별 선 그래프로 보여줘.", "vix", "VIXCLS"),
])
def test_explicit_fred_chart_requests_route_by_exact_series(question, kind, series):
    assert verified_observations.verified_observation_request(question) == kind
    assert list(verified_observations.FRED_CHART_SERIES[kind]) == [series]


def test_fred_probability_validates_dates_scale_and_series():
    snapshot = {"series": "STLPPM", "rows": [
        {"date":"2025-03-01","value":1.02},
        {"date":"2025-02-01","value":0.743},
        {"date":"2025-01-01","value":0},
        {"date":"2025-02-01","value":None},
        {"date":"2025-05-01","value":float("nan")},
        {"date":"bad","value":1},
    ]}
    assert verified_observations.fred_points("T10YIE", snapshot) == []
    assert verified_observations.fred_points("STLPPM", snapshot) == [
        {"date":"2025-01-01","value":0}, {"date":"2025-02-01","value":74.3}
    ]


@pytest.mark.asyncio
async def test_missing_probability_never_draws_empty_chart():
    async def read(query):
        return {"series": query.series, "rows": []}

    graph = build_research_canvas_agent(reader=read, validator=valid)
    events = [event async for event in graph.astream(
        {"question": "T10YIE 및 STLPPM의 흐름을 알려줘"}, stream_mode="custom")]
    patches = [event["program"] for event in events if event["type"] == "patch"]
    assert len(patches) == 2
    assert all("Chart(" not in program for program in patches)
    assert "불러오지 못했습니다" in next(x["message"] for x in events if x["type"]=="answer")


def test_probability_does_not_hide_a_small_monthly_change():
    note = verified_observations.fred_note("STLPPM", {"rows": [
        {"date": "2025-02-01", "value": .99963884},
        {"date": "2025-03-01", "value": .99957295},
    ]})
    assert "99.964% → 2025-03-01 99.957% (직전 대비 -0.007%p)" in note
