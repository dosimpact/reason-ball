from datetime import date

import pytest

from domains.research_canvas import commodity_prices as data
from graph.primary_graphs.research_canvas_agent.node.openui.panels.commodity_programs import (
    commodity_prices,
    commodity_request,
)


def test_eia_week_slots_preserve_missing_observations_and_year_boundary():
    source = """<table><tr>
    <td class="B6">&nbsp;&nbsp;2025 Dec-29 to Jan- 2</td>
    <td>1.25</td><td></td><td>-2</td><td></td><td>3.25</td>
    </tr></table>"""
    assert data.parse_eia_daily_table(source) == {
        date(2025, 12, 29): 1.25,
        date(2025, 12, 31): -2,
        date(2026, 1, 2): 3.25,
    }


def test_indexed_comparison_uses_recent_intersection_and_retains_raw_close(monkeypatch):
    first, second, third, fourth = (date(2026, 10, day) for day in (19, 20, 21, 22))
    observations = {
        "GC=F": {fourth: 30, first: 10, second: 15, third: 20},
        "SI=F": {first: 6, second: 8, fourth: 4},
    }
    monkeypatch.setattr(data, "_read_series", lambda code, count: observations[code])
    result = data.read_commodity_prices("GC=F,SI=F", 2, True)
    assert result["rows"] == [["2026-10-20", 15, 8], ["2026-10-22", 30, 4]]
    gold, silver = result["chart"]["series"]
    assert [point["value"] for point in gold["data"]] == [100, 200]
    assert [point["value"] for point in silver["data"]] == [100, 50]
    assert result["summary"][1][-2:] == [4, -50]
    assert result["displaySummary"][1][-2:] == ["4.000", -50]
    with pytest.raises(data.ResearchCanvasDataError, match="공통 관측치"):
        data.read_commodity_prices("GC=F,SI=F", 4, True)


@pytest.mark.parametrize(
    ("prompt", "expected"),
    [
        ("EIA의 WTI 현물 최근 7개 관측치를 선 차트로 보여 줘.", ([data.WTI], 7, False)),
        (
            "Compare GC=F and SI=F, last 30 common trading days, rebase to 100.",
            (["GC=F", "SI=F"], 30, True),
        ),
        ("COMEX 구리 선물(HG=F) 최근 12 거래일 종가 차트", (["HG=F"], 12, False)),
        ("WTI 현물은 FRED DCOILWTICO로 줘.", None),
        ("CG=F, GC=F 두 종목 차트", None),
        ("GC=F 선물의 COT 포지션", None),
    ],
)
def test_commodity_request_and_query_declaration(prompt, expected):
    request = commodity_request(prompt)
    assert request == expected
    if expected is not None:
        sections = commodity_prices(*request)
        assert sections[0][0] == ["commodity"]
        query = sections[0][1][0]
        assert ",".join(expected[0]) in query
        assert f"count:{expected[1]}" in query
