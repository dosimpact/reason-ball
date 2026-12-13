import json
from datetime import datetime

import profile_checks as checks
import pytest

from graph.agents.research_canvas_agent.nodes.openui.panels.market_programs import (
    volume_levels,
)

SOURCE = "https://finance.yahoo.com/quote/005930.KS/history/"


@pytest.fixture
def snapshots(tmp_path, monkeypatch):
    monkeypatch.setattr(checks, "_WINDOWS", {"1d": 4})
    days = [f"2024-03-{day:02}" for day in (4, 5, 6, 7)]
    kinds = ("지지", "저항", "저항")
    levels = [
        {"kind": kind, "price": price, "volume": volume}
        for kind, price, volume in zip(kinds, (8, 15, 12), (50, 60, 30), strict=True)
    ]
    bars = [
        {"time": day, "open": p, "high": p + 1, "low": p - 1, "close": p, "volume": v}
        for day, p, v in zip(days, (8, 15, 12, 10), (50, 60, 30, 10), strict=True)
    ]
    raw = {"chart": {"result": [{
        "meta": {
            "symbol": "005930.KS", "currency": "KRW", "dataGranularity": "1d",
            "exchangeTimezoneName": "Asia/Seoul",
        },
        "timestamp": [datetime.fromisoformat(day + "T09:00:00+09:00").timestamp() for day in days],
        "indicators": {
            "quote": [{k: [r[k] for r in bars] for k in ("open", "high", "low", "close", "volume")}],
            "adjclose": [{"adjclose": [r["close"] for r in bars]}],
        },
    }]}}
    output = {
        "asOf": days[-1], "close": 10, "levels": levels,
        "rows": [[x["kind"], x["price"], x["volume"]] for x in levels],
        "chart": {
            "as_of": days[-1], "bars": bars, "symbol": "005930.KS",
            "currency": "KRW", "interval": "1d", "auto_adjust": True, "source_url": SOURCE,
            "indicators": [{"series": [{"unit": "KRW", "values": [x["price"]] * 4}]} for x in levels],
        },
    }
    (_, declarations), = volume_levels("005930.KS")
    program = {"program": "\n".join(declarations)}
    (tmp_path / "samsung-volume-1d.raw.json").write_text(json.dumps(raw))
    return tmp_path, program, output


def test_profile_checks_real_bindings_and_independent_bins(snapshots):
    root, document, output = snapshots
    (root / "samsung-profile-1d.json").write_text(json.dumps(output))
    results = checks.profile_checks(document, "일봉과 주봉", root)
    assert len(results) == 7 and all(row["pass"] for row in results)


@pytest.mark.parametrize(("defect", "axis"), [
    ("date", "period"), ("volume", "number"), ("level", "number"),
    ("overlay", "ux"), ("source", "provenance"), ("switch", "fulfillment"),
])
def test_wrong_date_volume_level_overlay_source_and_week_switch_are_detected(snapshots, defect, axis):
    root, document, output = snapshots
    if defect == "date":
        output["chart"]["bars"][-1]["time"] = "2024-03-08"
    elif defect == "volume":
        output["chart"]["bars"][1]["volume"] += 10
    elif defect == "level":
        output["rows"][0][1] = 12
    elif defect == "overlay":
        output["chart"]["indicators"][1]["series"][0]["values"][0] = 8
    elif defect == "source":
        output["chart"]["source_url"] = "https://example.com/prices/"
    else:
        document["program"] = document["program"].replace('? "1d" : "1wk"', '? "1d" : "1d"')
    (root / "samsung-profile-1d.json").write_text(json.dumps(output))
    results = checks.profile_checks(document, "일봉과 주봉", root)
    assert any(row["axis"] == axis and not row["pass"] for row in results)
