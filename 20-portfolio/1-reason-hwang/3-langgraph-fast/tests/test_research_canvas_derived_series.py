"""Unit tests for FRED loader recovery, derived-series math, Z-score guards, and routing."""

from __future__ import annotations

import json
import math
from datetime import date
from types import SimpleNamespace

import httpx
import pytest

from domains.research_canvas import data as canvas_data
from domains.research_canvas import derived_series
from domains.research_canvas.derived_series import (
    DerivedSeriesRequest,
    read_derived_series,
)
from graph.agents.research_canvas_agent.nodes.openui.panels.derived_series_panel import (
    derived_series_panel,
)
from graph.agents.research_canvas_agent.nodes.openui.panels.observation_panel import (
    observation_catalog,
    observation_panel,
    zscore_panel_error,
)
from graph.agents.research_canvas_agent.nodes.planning import _view_errors
from graph.agents.research_canvas_agent.prompts.compose import select_prompt_profiles
from graph.agents.research_canvas_agent.schemas import PanelPlan, Plan
from graph.shared.tools import yahoo_finance


def test_fred_loader_parses_html_table_and_extra_rows(monkeypatch):
    monkeypatch.delenv("FRED_API_KEY", raising=False)
    sample_html = """
    <html><body>
      <table>
        <tr><th>2024-01-01</th><td>10.5</td></tr>
        <tr><th>2024-04-01</th><td>11.2</td></tr>
        <tr><th>2024-07-01</th><td>.</td></tr>
      </table>
      <div id="extra-rows">
        #2025-10-01| 12.0
        #2026-01-01| 12.5
      </div>
    </body></html>
    """
    calls = []

    def fake_read(url, params=None, **_kwargs):
        calls.append((url, params))
        return sample_html

    monkeypatch.setattr(canvas_data, "read_source", fake_read)
    rows = canvas_data.read_fred_observations("GDP", date(2024, 4, 1))
    assert calls[0][0] == "https://fred.stlouisfed.org/data/GDP"
    assert rows == [
        {"date": "2024-04-01", "value": 11.2},
        {"date": "2025-10-01", "value": 12.0},
        {"date": "2026-01-01", "value": 12.5},
    ]


def test_fred_loader_preserves_csv_compatibility(monkeypatch):
    monkeypatch.delenv("FRED_API_KEY", raising=False)
    csv_body = "observation_date,GDP\n2020-01-01,21000\n2020-04-01,19500\n"
    monkeypatch.setattr(canvas_data, "read_source", lambda *args, **kwargs: csv_body)
    rows = canvas_data.read_fred_observations("GDP", date(2025, 1, 1))
    assert rows == [
        {"date": "2020-01-01", "value": 21000.0},
        {"date": "2020-04-01", "value": 19500.0},
    ]


def test_fred_loader_uses_official_api_when_key_set(monkeypatch):
    monkeypatch.setenv("FRED_API_KEY", "test-key-123")
    captured = {}

    def fake_read(url, params=None, **_kwargs):
        captured["url"] = url
        captured["params"] = params
        return json.dumps(
            {
                "observations": [
                    {"date": "2025-01-01", "value": "."},
                    {"date": "2025-04-01", "value": "30000.5"},
                    {"date": "2025-07-01", "value": "30500.25"},
                ]
            }
        )

    monkeypatch.setattr(canvas_data, "read_source", fake_read)
    rows = canvas_data.read_fred_observations("GDP", date(2025, 1, 1))
    assert captured["url"] == "https://api.stlouisfed.org/fred/series/observations"
    assert captured["params"]["api_key"] == "test-key-123"
    assert captured["params"]["series_id"] == "GDP"
    assert rows == [
        {"date": "2025-04-01", "value": 30000.5},
        {"date": "2025-07-01", "value": 30500.25},
    ]


def test_fred_catalog_registers_fed_z1_and_world_bank_series():
    expected = {
        "BOGZ1LM883164105Q",
        "NCBEILQ027S",
        "FBCELLQ027S",
        "DDDM01USA156NWDB",
    }
    assert expected <= canvas_data.FRED_CATALOG.keys()
    assert expected <= canvas_data.FRED_UNITS.keys()


def _quarterly_fixture():
    eq, gdp = [], []
    # 12 completed quarters in 2023..2025
    idx = 0
    for year in (2023, 2024, 2025):
        for month in (1, 4, 7, 10):
            idx += 1
            ratio_pct = 150.0 + idx * 5.0 + (4.0 if idx % 2 == 0 else -4.0)
            gdp_b = 25000.0 + idx * 200.0
            eq_m = ratio_pct / 100.0 * gdp_b * 1000.0
            eq.append({"date": f"{year}-{month:02d}-01", "value": round(eq_m, 2)})
            gdp.append({"date": f"{year}-{month:02d}-01", "value": round(gdp_b, 2)})
    return {"BOGZ1LM883164105Q": eq, "GDP": gdp}


@pytest.mark.asyncio
async def test_derived_series_buffett_ratio_and_standardizations(monkeypatch):
    fixtures = _quarterly_fixture()
    monkeypatch.setattr(
        derived_series, "read_fred_observations", lambda code, _start: fixtures[code]
    )

    full = await read_derived_series(
        DerivedSeriesRequest(
            numerator_provider="fred",
            numerator_id="BOGZ1LM883164105Q",
            denominator_provider="fred",
            denominator_id="GDP",
            operation="percent_ratio",
            frequency="quarterly",
            lookback_years=5,
            standardization="full_sample_zscore",
        )
    )
    assert full["status"] == "ready"
    assert full["unit"] == "%"
    assert full["fieldUnits"]["zScore"] == "σ"
    assert full["defaultPlotFields"] == ["zScore"]
    assert full["isProxy"] is False
    assert full["observationCount"] == 12
    assert full["rows"][-1]["period"] == "2025-Q4"
    assert full["rows"][-1]["date"] == "2025-10-01"
    assert 150 < full["rows"][0]["value"] < full["rows"][-1]["value"] < 230
    assert full["referenceLines"]["zScore"][0]["color"] == "chart-down"
    assert full["referenceLines"]["zScore"][2]["price"] == 0.0
    assert full["referenceLines"]["zScore"][4]["color"] == "chart-up"
    # Population z-score mean ≈ 0 and stdev ≈ 1
    zs = [row["zScore"] for row in full["rows"]]
    assert math.isclose(sum(zs) / len(zs), 0.0, abs_tol=1e-3)
    assert math.isclose(math.sqrt(sum(z * z for z in zs) / len(zs)), 1.0, abs_tol=1e-3)

    detrended = await read_derived_series(
        DerivedSeriesRequest(
            numerator_provider="fred",
            numerator_id="BOGZ1LM883164105Q",
            denominator_provider="fred",
            denominator_id="GDP",
            operation="percent_ratio",
            frequency="quarterly",
            lookback_years=5,
            standardization="detrended_zscore",
        )
    )
    assert detrended["status"] == "ready"
    assert "trend" in detrended["rows"][-1]
    assert detrended["fieldUnits"]["trend"] == "%"
    dz = [row["zScore"] for row in detrended["rows"]]
    assert math.isclose(sum(dz) / len(dz), 0.0, abs_tol=1e-3)
    # Detrended last point should be smaller in magnitude than upward-drifted full-sample z-score
    assert abs(detrended["rows"][-1]["zScore"]) < abs(full["rows"][-1]["zScore"])

    rolling = await read_derived_series(
        DerivedSeriesRequest(
            numerator_provider="fred",
            numerator_id="BOGZ1LM883164105Q",
            denominator_provider="fred",
            denominator_id="GDP",
            operation="percent_ratio",
            frequency="quarterly",
            lookback_years=5,
            standardization="rolling_zscore",
            rolling_periods=4,
        )
    )
    assert rolling["status"] == "ready"
    assert rolling["rows"][0]["zScore"] is None
    assert rolling["rows"][2]["zScore"] is None
    assert rolling["rows"][3]["zScore"] is not None
    assert rolling["rows"][-1]["rollingMean"] is not None


@pytest.mark.asyncio
async def test_derived_series_blocks_index_proxy_without_explicit_flag(monkeypatch):
    def fake_yahoo(symbol, interval, count, auto_adjust):
        return SimpleNamespace(
            prices=[
                SimpleNamespace(
                    trading_date=date(2024, 1, 15), close=48000.0, currency="USD", is_partial=False
                ),
                SimpleNamespace(
                    trading_date=date(2024, 4, 15), close=50000.0, currency="USD", is_partial=False
                ),
                SimpleNamespace(
                    trading_date=date(2024, 7, 15), close=53000.0, currency="USD", is_partial=False
                ),
            ]
        )

    monkeypatch.setattr(yahoo_finance, "fetch_historical_prices", fake_yahoo)
    monkeypatch.setattr(
        derived_series,
        "read_fred_observations",
        lambda _code, _start: [
            {"date": "2024-01-01", "value": 28000.0},
            {"date": "2024-04-01", "value": 28500.0},
            {"date": "2024-07-01", "value": 29000.0},
        ],
    )

    rejected = await read_derived_series(
        DerivedSeriesRequest(
            numerator_provider="yahoo",
            numerator_id="^W5000",
            denominator_provider="fred",
            denominator_id="GDP",
            operation="percent_ratio",
            frequency="quarterly",
            lookback_years=5,
            allow_index_proxy=False,
        )
    )
    assert rejected["status"] == "incompatible_series"
    assert "allow_index_proxy" in rejected["reason"]

    accepted = await read_derived_series(
        DerivedSeriesRequest(
            numerator_provider="yahoo",
            numerator_id="^W5000",
            denominator_provider="fred",
            denominator_id="GDP",
            operation="percent_ratio",
            frequency="quarterly",
            lookback_years=5,
            allow_index_proxy=True,
        )
    )
    assert accepted["status"] == "ready"
    assert accepted["isProxy"] is True
    assert "%" not in accepted["unit"] and "%" not in accepted["title"]
    assert "프록시" in accepted["unit"]
    assert "프록시" in accepted["scopeNote"]


@pytest.mark.asyncio
async def test_derived_panel_and_observation_panel_render_reference_lines(monkeypatch):
    fixtures = _quarterly_fixture()
    monkeypatch.setattr(
        derived_series, "read_fred_observations", lambda code, _start: fixtures[code]
    )
    args = {
        "numerator_provider": "fred",
        "numerator_id": "BOGZ1LM883164105Q",
        "denominator_provider": "fred",
        "denominator_id": "GDP",
        "operation": "percent_ratio",
        "frequency": "quarterly",
        "lookback_years": 5,
        "standardization": "full_sample_zscore",
    }
    payload = await read_derived_series(DerivedSeriesRequest(**args))
    obs = {"tool": "analyze_derived_series", "args": args, "payload": payload}
    catalog = observation_catalog({"observation_1": obs})
    assert catalog["observation_1"]["defaultPlotFields"] == ["zScore"]
    assert "zScore" in catalog["observation_1"]["referenceLines"]

    panel = PanelPlan(
        title="버핏지수 Z-score 차트",
        type="observation",
        observation_id="observation_1",
        dataset="rows",
        category="date",
        value_fields=["zScore"],
        plot="line",
    )
    lines = derived_series_panel("p1", obs, panel)
    joined = "\n".join(lines)
    assert 'Query("research_canvas_derived_series"' in joined
    assert "FinancialSeriesChart(" in joined
    assert 'priceLines:' in joined
    assert '"chart-down"' in joined and '"chart-up"' in joined and '"chart-neutral"' in joined
    assert "0σ" in joined and "+2σ" in joined and "-2σ" in joined

    rendered = observation_panel({"observation_1": obs}, panel)
    assert "FinancialSeriesChart(" in rendered
    assert '"priceLines":' in rendered


def test_zscore_guard_rejects_raw_single_series():
    raw_obs = {
        "observation_1": {
            "tool": "read_fred_series",
            "args": {"series": "BOGZ1LM883164105Q"},
            "payload": {
                "status": "ready",
                "unit": "Millions of U.S. Dollars",
                "fieldUnits": {"value": "Millions of U.S. Dollars"},
                "rows": [{"date": "2025-10-01", "value": 67000000}],
            },
        }
    }
    bad_panel = PanelPlan(
        title="미국 버핏지수 — 16개 분기 창 z-score",
        type="observation",
        observation_id="observation_1",
        dataset="rows",
        category="date",
        value_fields=["value"],
        plot="line",
    )
    assert zscore_panel_error(bad_panel, raw_obs["observation_1"]["payload"]) is not None
    issues = _view_errors(Plan(panels=[bad_panel]), raw_obs)
    assert any("Z-score" in issue for issue in issues)


def test_prompt_routing_selects_macro_for_buffett_and_zscore():
    for prompt in (
        "버핏지수를 z score 기반의 차트로 표현해줘.",
        "Valley AI의 버핏지수 현재 값을 알려줘.",
        "Buffett Indicator z-score chart",
        "미국 시가총액 대비 GDP 비율 표준화 점수 추이",
    ):
        assert select_prompt_profiles(prompt).primary == "macro"

def test_zscore_request_rejects_raw_chart_even_with_generic_title():
    panel = PanelPlan(
        title="미국 기업 가치", type="observation", plot="line",
        observation_id="raw", category="date", value_fields=["value"],
    )
    raw = {"raw": {"tool": "read_fred_series", "payload": {
        "rows": [{"date": "2025-10-01", "value": 67000000}],
        "fieldUnits": {"value": "Millions of U.S. Dollars"},
    }}}
    assert any("zScore" in issue for issue in _view_errors(
        Plan(panels=[panel]), raw, "버핏지수를 z score 차트로 표현해줘"
    ))


def test_wilshire_definition_is_retained_on_chart_followup():
    from graph.agents.research_canvas_agent.nodes.turn_execution import _requires_unavailable_wilshire

    exact = "Valley AI의 버핏지수는 Wilshire 5000 구성종목 시가총액 합 / GDP야"
    assert _requires_unavailable_wilshire(exact, [])
    assert _requires_unavailable_wilshire("그걸 Z-score 차트로 표현해줘", [exact])
    assert not _requires_unavailable_wilshire("Fed Z.1 기준으로 Z-score 차트를 만들어줘", [exact])
    assert not _requires_unavailable_wilshire("버핏지수 Z-score 차트로 표현해줘", [])
    assert _requires_unavailable_wilshire(
        "그걸 Z-score 차트로 표현해줘", [exact, "그걸 Z-score 차트로 표현해줘"]
    )
    assert not _requires_unavailable_wilshire(
        "그걸 Z-score 차트로 표현해줘", [exact, "미국 실업률을 알려줘"]
    )
    assert not _requires_unavailable_wilshire(
        "그걸 Z-score 차트로 표현해줘", [exact, "Fed Z.1 기준으로 계산해줘"]
    )


@pytest.mark.parametrize(
    ("failure", "status", "message"),
    [
        ("forbidden", 502, "HTTP 403"),
        ("timeout", 504, "시간이 초과"),
        ("empty", 404, "유효한 관측값이 없습니다"),
    ],
)
def test_fred_api_failures_distinguish_cause_without_exposing_key(
    monkeypatch, failure, status, message,
):
    monkeypatch.setenv("FRED_API_KEY", "fixture-secret")

    def handler(request):
        assert request.url.params["api_key"] == "fixture-secret"
        if failure == "timeout":
            raise httpx.ReadTimeout("upstream timed out", request=request)
        if failure == "forbidden":
            return httpx.Response(403, json={"error_message": "fixture-secret"})
        return httpx.Response(200, json={"observations": []})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        monkeypatch.setattr(canvas_data.httpx, "stream", client.stream)
        with pytest.raises(canvas_data.ResearchCanvasDataError) as exc:
            canvas_data.read_fred_observations("GDP", date(2025, 1, 1))
    assert exc.value.status == status
    assert message in str(exc.value)
    assert "fixture-secret" not in str(exc.value)
