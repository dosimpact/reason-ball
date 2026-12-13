import pytest
from cli_checks import cli_checks

from graph.agents.research_canvas_agent.nodes.openui.panels.market_programs import (
    business_cycle,
    cycle_coverage,
)


@pytest.fixture
def published_cli(tmp_path):
    (tmp_path / "oecd-cli.csv").write_text(
        "REF_AREA,FREQ,MEASURE,UNIT_MEASURE,ADJUSTMENT,TRANSFORMATION,METHODOLOGY,UNIT_MULT,TIME_PERIOD,OBS_VALUE\n"
        "USA,M,LI,IX,AA,IX,H,0,2024-06,100.01\n"
        "USA,M,LI,IX,AA,IX,H,0,2024-07,101.23\n"
    )
    (tmp_path / "fred-cli.html").write_text(
        "<table><tr><th>Last Updated</th><td>2024-07-12 CST</td></tr>"
        "<tr><th>2024-06-01</th><td>99.08</td></tr></table>"
    )
    snapshot = {
        "oecd": [
            {"date": "2024-06-01", "value": 100.01},
            {"date": "2024-07-01", "value": 101.23},
        ],
        "fred": [{"date": "2024-06-01", "value": 99.08}],
        "fetched": "2024-08-07",
        "fredUpdated": "2024-07-12",
        "common": [["2024-06-01", 100.01, 99.08, 0.93]],
    }
    ((_, declarations),) = business_cycle(snapshot)
    return tmp_path, "\n".join(declarations), cycle_coverage(snapshot)


def test_oecd_and_fred_independent_reference_checks(published_cli):
    ref_dir, program, answer = published_cli
    checks = cli_checks({"program": program}, answer, ref_dir)
    assert len(checks) == 5 and all(c["pass"] for c in checks)


@pytest.mark.parametrize(
    ("old", "new", "axis"),
    [
        ("2024-07-01", "2024-08-01", "period"),
        ("99.08", "90.01", "number"),
        ("FRED 지수", "FRED (%)", "unit"),
        ("https://fred.stlouisfed.org/", "https://example.com/", "provenance"),
        ("조회일 2024-08-07", "조회일 2024-86-07", "period"),
    ],
)
def test_oecd_references_reject_wrong_value_date_unit_and_source(
    published_cli, old, new, axis
):
    ref_dir, program, answer = published_cli
    checks = cli_checks(
        {"program": program.replace(old, new)}, answer.replace(old, new), ref_dir
    )
    assert any(c["axis"] == axis and not c["pass"] for c in checks)
