from graph.agents.research_canvas_agent.nodes.openui.panels.price_evidence import (
    price_evidence_view,
)


def snapshot(closes, volumes, values=None, name="RSI"):
    bars = [
        {"time": f"2026-01-{index:02d}", "open": close, "high": close + 1, "low": close - 1,
         "close": close, "volume": volume}
        for index, (close, volume) in enumerate(zip(closes, volumes, strict=True), 1)
    ]
    indicators = [{"name": name, "status": "success", "series": [{"values": values}]}] if values else []
    return {"symbol": "AAPL", "currency": "USD", "bars": bars, "indicators": indicators}


def test_volume_order_and_chart_markers_use_different_orders():
    result = price_evidence_view(snapshot([10, 11, 12], [20, 80, 40]), "volume_ranking", limit=2)
    chart, table = result[1:]
    assert chart.index("거래량 1위") < chart.index("거래량 2위")
    assert '["2026-01-02",11,12,10,11,80]' in table
    assert '["2026-01-03",12,13,11,12,40]' in table


def test_strict_threshold_uses_same_dates_and_excludes_equality():
    result = price_evidence_view(
        snapshot([10, 11, 12, 13], [1, 1, 1, 1], [None, 70, 70.1, 69]),
        "indicator_threshold", indicator="RSI", threshold=70,
    )
    table = result[-1]
    assert "조건 충족 1일" in table
    assert '["2026-01-03",12,70.1]' in table
    assert "2026-01-02" not in table


def test_band_breaches_exclude_equality_and_keep_unavailable_days_out():
    snap = snapshot([7, 8, 9, 11, 5], [1] * 5)
    snap["indicators"] = [{"name": "BBANDS", "status": "success", "series": [
        {"role": "upper", "values": [None, 10, 10, 10, 10]},
        {"role": "middle", "values": [None, 8, 8, 8, 8]},
        {"role": "lower", "values": [None, 6, 9, 6, 6]},
    ]}]
    *_, table = price_evidence_view(snap, "band_breaches")
    assert '["2026-01-04",11,"상단 위",10,6]' in table
    assert '["2026-01-05",5,"하단 아래",10,6]' in table
    assert "2026-01-03" not in table


def test_atr_keeps_price_direction_independent_and_breaks_at_null():
    result = price_evidence_view(
        snapshot([10, 9, 8, 7, 6, 5], [1] * 6, [1, 2, 3, None, 4, 5], name="ATR"),
        "indicator_rising", indicator="ATR",
    )
    table = result[-1]
    assert '["2026-01-01","2026-01-03",1,3,2,-2]' in table
    assert '["2026-01-05","2026-01-06",4,5,1,-1]' in table


def test_calendar_window_slices_indicator_values_on_the_same_bar_index():
    data = snapshot([10, 11, 12, 13], [1] * 4, [79, 69, 72, 65])
    for bar, day in zip(data["bars"], ["2026-02-27", "2026-02-28", "2026-03-03", "2026-03-31"], strict=True):
        bar["time"] = day
    items = price_evidence_view(data, "indicator_threshold", indicator="RSI", threshold=70, months=1)
    assert "달력 시작일 2026-02-28" in items[1]
    assert "2026-02-27" not in "".join(items)
    assert '["2026-03-03",12,72]' in items[-1]


def test_rsi_is_seeded_before_the_visible_window_and_matches_talib():
    from types import SimpleNamespace

    import numpy as np
    import talib

    from domains.technical_analysis.chart_v2 import build_v2
    from graph.agents.research_canvas_agent.tools.research.market_rsi import (
        describe_rsi,
        rsi_evidence,
        rsi_observations,
    )
    from tests.technical_analysis_fixtures import make_prices

    prices = make_prices(313)
    data = build_v2(prices, {}, [], 63, SimpleNamespace(indicators=[], warnings=[]))
    assert len(data["bars"]) == 63
    assert len(data["origin"]["rsiWarmupCloses"]) == 250
    for period in (2, 14, 50):
        expected = talib.RSI(np.array([float(p.close) for p in prices]), period)[-63:]
        observations = rsi_observations(data, period)
        assert [o["time"] for o in observations] == [bar["time"] for bar in data["bars"]]
        np.testing.assert_allclose([o["value"] for o in observations], expected)
        latest = rsi_evidence(data, period)
        assert latest["value"] == round(float(expected[-1]), 2)
        assert latest["warmupBarsInDisplayedWindow"] == 0
        assert latest["priorBars"] == 250
        assert latest["asOf"] == data["as_of"]
        assert data["as_of"] in describe_rsi(latest)
        assert f"{expected[-1]:.2f}" in describe_rsi(latest)


def test_short_rsi_window_uses_real_history_and_never_fills_missing_values():
    from graph.agents.research_canvas_agent.tools.research.market_rsi import (
        describe_rsi,
        rsi_evidence,
    )

    data = snapshot([12, 13], [10, 20])
    assert rsi_evidence(data, 3)["value"] is None
    assert "부족" in describe_rsi(rsi_evidence(data, 3))
    data["origin"] = {"rsiWarmupCloses": [12, 13, 11, 16, 15]}
    assert rsi_evidence(data, 3)["value"] == 47.77


def test_chart_indicators_keep_last_bar_date_and_missing_values():
    from graph.agents.research_canvas_agent.tools.research.market_indicators import (
        indicator_notes,
        latest_indicators,
    )

    data = snapshot([98, 105], [1, 2])
    data["indicators"] = [
        {
            "name": "BBANDS", "status": "success", "parameters": {"timeperiod": 20},
            "series": [{"role": role, "values": [None, value]} for role, value in (
                ("upper", 110.25), ("middle", 101.134), ("lower", 92.018),
            )],
        },
        {
            "name": "ATR", "status": "success", "parameters": {"timeperiod": 14},
            "series": [{"key": "atr", "values": [2.23, 3.43]}],
        },
    ]
    chart = {"ticker": "TEST", "currency": data["currency"], "indicators": latest_indicators(data)}
    bands, atr = indicator_notes(chart)
    assert "2026-01-02" in bands and "상단 110.25, 중심 101.13, 하단 92.02 USD" in bands
    assert "2026-01-02" in atr and "ATR(14)" in atr and "3.43 USD" in atr
    assert indicator_notes(chart, answer="ATR은 3.43 USD입니다.") == [bands]
    data["indicators"][1]["series"][0]["values"].pop()
    chart["indicators"] = latest_indicators(data)
    assert chart["indicators"][1]["values"]["atr"] is None
    assert "유효값" in indicator_notes(chart)[1]
