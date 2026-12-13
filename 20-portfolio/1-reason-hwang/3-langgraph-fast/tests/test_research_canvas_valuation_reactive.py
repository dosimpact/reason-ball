"""Independently verify what a cash-flow calculator displays after an edit."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from domains.research_canvas.valuation import ValuationRequest, value_scenario
from graph.agents.research_canvas_agent.nodes.openui.panels.valuation_model import (
    valuation_panel,
)
from server.research_canvas.router import router

RECOVERY = {
    "method": "fcff_recovery",
    "currency": "USD",
    "revenue": 1000,
    "starting_margin_pct": -5,
    "target_margin_pct": 9,
    "growth_pct": 4,
    "net_debt": -25,
    "shares": 10,
    "years": 4,
    "discount_pct": 12,
    "terminal_growth_pct": 2,
    "price": 150,
}


def _estimate(data):
    return value_scenario(ValuationRequest.model_validate(data))


def _line(result, name):
    return next(row for row in result["table"] if row[0].startswith(name))


def _independent_recovery(data, target_pct=None):
    years = data["years"]
    growth, wacc, terminal, first, target = (
        value / 100
        for value in (
            data["growth_pct"],
            data["discount_pct"],
            data["terminal_growth_pct"],
            data["starting_margin_pct"],
            data["target_margin_pct"] if target_pct is None else target_pct,
        )
    )
    annual = [
        (
            year,
            data["revenue"] * (1 + growth) ** year,
            first * (1 - year / years) + target * year / years,
        )
        for year in range(1, years + 1)
    ]
    forecast = sum(
        sales * margin / (1 + wacc) ** year for year, sales, margin in annual
    )
    _, sales, margin = annual[-1]
    residual = sales * margin / (1 + wacc) ** years * (1 + terminal) / (wacc - terminal)
    return (forecast + residual - data["net_debt"]) / data["shares"], annual


def test_recovery_edit_updates_price_delta_hurdle_projection_and_first_year_monitor():
    current = {**RECOVERY, "growth_pct": 7, "target_margin_pct": 12, "discount_pct": 11}
    result = _estimate(current)
    prior = _estimate(RECOVERY)
    price, annual = _independent_recovery(current)
    assert result["rows"][0]["perShare"] == pytest.approx(price)
    assert result["rows"] != prior["rows"]
    assert result["summary"] != prior["summary"]
    assert result["projectionTable"] != prior["projectionTable"]
    assert result["projectionChart"] != prior["projectionChart"]
    assert result["sensitivity"] != prior["sensitivity"]
    assert (
        _line(result, "입력 비교 가격 대비 차이")[1]
        == f"{(price / current['price'] - 1) * 100:+z,.2f}"
    )
    assert f"{price:,.2f} USD/주" in result["comparison"]
    assert result["sensitivity"][1][2] == f"{price:,.2f}"
    for (year, sales, margin), tab, point in zip(
        annual,
        result["projectionTable"][1:],
        result["projectionChart"][1:],
        strict=True,
    ):
        assert tab == [
            f"{year}년 차",
            f"{sales:,.2f}",
            f"{100 * margin:z,.2f}",
            f"{sales * margin:z,.2f}",
        ]
        assert point["가정 FCF 마진"] == pytest.approx(100 * margin)
        assert point["시점"] == tab[0]
    hurdle = float(result["table"][-1][1])
    assert _independent_recovery(current, target_pct=hurdle)[0] == pytest.approx(
        current["price"], abs=0.0001
    )
    assert f"{annual[0][1]:,.2f} USD" in result["monitor"]
    assert f"{100 * annual[0][2]:z.2f}%" in result["monitor"]
    assert all(result["appliedInputs"][key] == value for key, value in current.items())


def test_price_only_edit_changes_comparison_and_hurdle_without_changing_intrinsic_value():
    first = _estimate(RECOVERY)
    edited = _estimate({**RECOVERY, "price": 170})
    assert edited["comparison"] != first["comparison"]
    assert edited["table"][-1] != first["table"][-1]
    assert edited["rows"] == first["rows"]
    assert edited["sensitivity"] == first["sensitivity"]
    assert edited["projectionChart"] == first["projectionChart"]


def test_immediate_path_and_fcff_hurdle_match_the_same_request():
    current = {
        "method": "fcff_dcf",
        "fcff": 75,
        "shares": 20,
        "net_debt": 15,
        "price": 65,
        "years": 3,
        "growth_pct": 5,
        "discount_pct": 10,
        "terminal_growth_pct": 2,
    }
    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as client:
        response = client.get("/valuation", params=current)
    assert response.status_code == 200
    result = response.json()
    assert result["projectionChart"][0]["가정 FCFF"] == 75
    assert result["projectionChart"][-1]["가정 FCFF"] == pytest.approx(75 * 1.05**3)
    assert result["projectionTable"][-1][1] == f"{75 * 1.05**3:,.2f}"
    assert result["sensitivity"][1][2] == f"{result['rows'][0]['perShare']:,.2f}"
    required = float(
        _line(result, "입력 비교 가격을 설명할 기준 FCFF")[1].replace(",", "")
    )
    assert _estimate({**current, "fcff": required})["rows"][0][
        "perShare"
    ] == pytest.approx(65, abs=0.005)


def test_invalid_input_never_reuses_cached_chart_or_conclusion():
    result = _estimate({**RECOVERY, "discount_pct": RECOVERY["terminal_growth_pct"]})
    assert (
        result["status"] == "invalid"
        and not result["rows"]
        and not result["sensitivity"]
    )
    assert not any(
        key in result
        for key in ("projectionChart", "projectionTable", "monitor", "comparison")
    )


def test_panel_only_renders_comparison_and_path_when_current_query_matches_inputs():
    current = ValuationRequest.model_validate(RECOVERY)
    result = value_scenario(current)
    program = "\n".join(
        valuation_panel(
            "recovery",
            {
                **result,
                "inputs": current.model_dump(exclude_none=True),
                "source": "근거 시점 · 초기 조건",
            },
        )
    )
    query = "recovery_valuationData"
    assert program.count('Query("research_canvas_valuation"') == 1
    for field in (
        "summary",
        "comparison",
        "table",
        "sensitivity",
        "projectionChart",
        "projectionTable",
        "monitor",
        "limits",
    ):
        assert f"{query}.{field}" in program
    for key in ("growth_pct", "target_margin_pct", "discount_pct", "price"):
        assert f"{query}.appliedInputs.{key} == $recovery_{key}" in program
    assert f'{query}.status == "ready"' in program and f"@Run({query})" in program
    assert result["summary"] not in program
    assert "근거 시점 · 초기 조건" in program
