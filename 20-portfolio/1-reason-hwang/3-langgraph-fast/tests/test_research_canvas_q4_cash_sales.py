from copy import deepcopy

import pytest

from domains.research_canvas import cash_flow as cash

_END = "2025-12-31"
_Q4 = ("2025-10-01", _END)
_ANNUAL = "0000001200-26-000007"
_INTERIM = "0000001200-25-000009"
_DIRECT = "0000001200-26-000006"
_BASE = "https://www.sec.gov/Archives/edgar/data/1200"
_URLS = {
    _ANNUAL: f"{_BASE}/000000120026000007/annual.htm",
    _INTERIM: f"{_BASE}/000000120025000009/q3.htm",
}
_RELEASE = f"{_BASE}/000000120026000006/press.htm"
_DOCUMENT = """<body>
<div>Consolidated Statements of Income</div><div>(In millions, except per share amounts)</div>
<table>
<tr><td></td><td colspan="4">Quarter Ended December 31,</td><td colspan="4">Year Ended December 31,</td></tr>
<tr><td></td><td colspan="2">2024</td><td colspan="2">2025</td>
<td colspan="2">2024</td><td colspan="2">2025</td></tr>
<tr><td>Revenues</td><td>$</td><td>27,028</td><td>$</td><td>33,128</td>
<td>$</td><td>100,224</td><td>$</td><td>114,288</td></tr>
<tr><td>Operating income</td><td>880</td></tr>
</table></body>"""


def test_exhibit_revenue_binds_the_right_year_and_quarter_columns():
    assert cash._reported_q4_sales(_DOCUMENT, _END) == (33_128e6, 1_000_000)


@pytest.mark.parametrize("broken", [
    _DOCUMENT.replace("Quarter Ended December 31,", "Quarter Ended September 30,"),
    _DOCUMENT.replace("Consolidated Statements of Income", "Digital Services Segment"),
    _DOCUMENT.replace("In millions", "In EUR millions"),
    _DOCUMENT.replace("33,128", ""),
    _DOCUMENT.replace("<td colspan=\"2\">2025</td>", "<td colspan=\"2\">2026</td>"),
])
def test_exhibit_revenue_does_not_impute_wrong_year_month_currency_or_scope(broken):
    assert cash._reported_q4_sales(broken, _END) is None


def _raw_facts():
    return {
        cash.TAGS["sales"][0]: {
            "units": {"USD": [
                {"form": "10-K", "start": "2025-01-01", "end": _END,
                 "accn": _ANNUAL, "filed": "2026-02-04", "val": 114_288e6},
                {"form": "10-Q", "start": "2025-01-01", "end": "2025-09-30",
                 "accn": _INTERIM, "filed": "2025-11-05", "val": 81_159e6},
            ]},
        },
    }


def test_q4_direct_amount_with_rounding_gap_takes_precedence(monkeypatch):
    release_source = {"form": "8-K", "filed": "2026-02-03", "accn": _DIRECT}
    monkeypatch.setattr(cash, "_direct_q4_exhibit", lambda *_: (33_128e6, 1_000_000, release_source))
    metrics = {"cfo": {_Q4: (15e6, [])}, "sales": {_Q4: (33_129e6, [])}}
    lines = cash._reconcile_q4_sales("SAMPLE", _raw_facts(), "2026-02-07", {},
                                    {**_URLS, _DIRECT: _RELEASE}, metrics, None)
    assert metrics["sales"][_Q4][0] == pytest.approx(33_128e6)
    assert len(metrics["sales"][_Q4][1]) == 3
    message = " ".join(lines)
    assert "33,129.00" in message and "33,128.00" in message and "반올림" in message
    assert "2026-02-03" in message and "2026-02-04" in message and "2025-11-05" in message


def test_materially_conflicting_direct_q4_revenue_stays_visible_without_selection(monkeypatch):
    release_source = {"form": "8-K", "filed": "2026-02-03", "accn": _DIRECT}
    monkeypatch.setattr(cash, "_direct_q4_exhibit", lambda *_: (32_900e6, 1_000_000, release_source))
    metrics = {"cfo": {_Q4: (15e6, [])}, "sales": {_Q4: (33_129e6, [])}}
    lines = cash._reconcile_q4_sales("SAMPLE", deepcopy(_raw_facts()), "2026-02-07", {},
                                    {**_URLS, _DIRECT: _RELEASE}, metrics, None)
    assert _Q4 not in metrics["sales"]
    assert "비교 보류" in " ".join(lines)
