import json
from datetime import date, timedelta

import pytest
from reference_checks import atr, independent


def test_wilder_seed_previous_close_and_gap():
    series = [
        {"high": h, "low": l, "close": c}
        for h, l, c in [(8, 1, 2), (6, 4, 6), (7, 5, 7), (4, 2, 3)]
    ]
    assert atr(series, 2) == 4  # first two ranges 4 and 2; gap down to 2
    with pytest.raises(ValueError):
        atr(series, 4)


@pytest.mark.parametrize(
    ("old", "bad", "axis"),
    [
        ("10.00", "11.00", "number"),
        ("USD", "KRW", "unit"),
        ("2025-01-01", "2026-01-01", "period"),
        (
            "https://finance.yahoo.com/quote/SPY/history/",
            "https://example.org",
            "provenance",
        ),
        ('count:"52"', 'count:"51"', "ux"),
    ],
)
def test_wrong_market_snapshot(tmp_path, old, bad, axis):
    rows = [
        {
            "date": (date(2025, 1, 1) + timedelta(weeks=i)).isoformat(),
            "close": 10 + i,
            "currency": "USD",
            "adjusted": True,
            "partial": False,
        }
        for i in range(52)
    ]
    link = "https://finance.yahoo.com/quote/SPY/history/"
    (tmp_path / "SPY-1wk-1.json").write_text(json.dumps({"data": rows, "source": link}))
    answer = f"SPY 수정 USD 2025-01-01 10.00 2025-12-24 61.00 {link}"
    p = '$ticker = "SPY"\nFinancialChartPlot(auto_adjust,count:"52")'

    def checks(before, after):
        return independent(
            11,
            {
                "program": p.replace(before, after),
                "blocks": [
                    {"query": {"ticker": "SPY", "interval": "1wk", "count": 52}}
                ],
            },
            answer.replace(before, after),
            tmp_path,
        )

    assert all(c["pass"] for c in checks(old, old))
    assert any(c["axis"] == axis and c["pass"] is False for c in checks(old, bad))


def test_missing_reference_is_unresolved(tmp_path):
    assert independent(28, {}, "", tmp_path)[-1]["pass"] is None
