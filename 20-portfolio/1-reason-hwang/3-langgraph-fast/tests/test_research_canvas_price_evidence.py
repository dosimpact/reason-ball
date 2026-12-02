from graph.primary_graphs.research_canvas_agent.node.openui.panels.price_evidence import (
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
