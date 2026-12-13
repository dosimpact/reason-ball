"""Exercise calendar alignment against independently generated monthly levels."""

import json
from datetime import date

import pytest
import pytest_asyncio
from reference_checks import charts, independent, shifted

from graph.agents.research_canvas_agent.nodes.openui.panels.index_change_panel import (
    index_change_panel,
)
from graph.agents.research_canvas_agent.tools.research import monthly_comparison
from graph.agents.research_canvas_agent.tools.research.verified_observations import (
    verified_observation_summary,
)


@pytest_asyncio.fixture
async def monitor(monkeypatch, tmp_path):
    codes = ["CPIAUCSL", "CPILFESL", "PCEPI", "PCEPILFE"]
    # A gap inside just one series, a gap for all, and a release lag.
    last = "2024-03"
    data = {}
    for i, k in enumerate(codes):
        omit = {5}
        if i == 1:
            omit.add(12)
        if i == 3:
            omit.add(0)
        data[k] = [
            {"date": shifted(last, j) + "-01", "value": float(300 + i * 10 - j)}
            for j in reversed(range(48))
            if j not in omit
        ]
        (tmp_path / (k + ".json")).write_text(
            json.dumps(
                {"source": "https://fred.stlouisfed.org/series/" + k, "data": data[k]}
            )
        )

    class Today(date):
        @classmethod
        def today(cls):
            return cls(2024, 4, 5)

    monkeypatch.setattr(monthly_comparison, "date", Today)
    monkeypatch.setattr(
        monthly_comparison, "read_fred_observations", lambda code, start: data[code]
    )
    payload = await monthly_comparison.calculate_monthly_index_changes.ainvoke(
        {"series_ids": codes, "months": 36}
    )
    program = "\n".join(index_change_panel("test", payload))
    return program, payload, tmp_path


@pytest.mark.asyncio
async def test_calendar_gaps_are_not_zero_or_prior_observation(monitor):
    program, payload, _ = monitor
    year, month = charts(program)
    assert len(month) == len(year) == 36
    assert year[-1]["CPILFESL"] is None and month[-1]["CPILFESL"] is not None
    assert year[-1]["PCEPILFE"] is None and month[-1]["PCEPILFE"] is None
    assert month[-5]["CPIAUCSL"] is None and year[-5]["CPIAUCSL"] is not None
    for rows in [year, month]:
        assert rows[-6]["date"] == "2023-10"
        assert all(v is None for k, v in rows[-6].items() if k != "date")
    assert payload["latest"][-1]["date"] == "2024-02-01"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "fault", ["zero", "interpolate", "skip", "hide", "table", "date"]
)
async def test_calendar_rejects_corrupted_output(monitor, fault):
    program, payload, folder = monitor
    text = verified_observation_summary("inflation", {"one": {"payload": payload}})

    def checks(p):
        return independent(19, {"program": p}, text, folder)

    assert all(item["pass"] for item in checks(program))
    yoy, mom = charts(program)
    rows = mom if fault == "skip" else yoy
    before = json.dumps(rows, ensure_ascii=False)
    if fault == "zero":
        rows[-1]["CPILFESL"] = 0
    if fault == "interpolate":
        rows[-6]["CPIAUCSL"] = (rows[-5]["CPIAUCSL"] + rows[-7]["CPIAUCSL"]) / 2
    if fault == "skip":
        rows[-5]["CPIAUCSL"] = 100 * (296 / 294 - 1)
    if fault == "hide":
        rows.pop(-6)
    if fault == "date":
        rows[-1]["date"] = rows[-2]["date"]
    changed = program.replace(before, json.dumps(rows, ensure_ascii=False))
    if fault == "table":
        changed = program.replace('"—"', '"0.00%"', 1)
    assert changed != program and any(item["pass"] is False for item in checks(changed))
