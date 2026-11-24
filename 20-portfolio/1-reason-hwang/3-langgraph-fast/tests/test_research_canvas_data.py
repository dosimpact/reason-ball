from copy import deepcopy

from domains.research_canvas.data import _segment_revenue, trailing_eps


def test_per_requires_matching_contiguous_available_quarters():
    periods = [
        ("2025-10-01", "2025-12-31", "2026-02-15"),
        ("2025-07-01", "2025-09-30", "2025-10-20"),
        ("2025-04-01", "2025-06-30", "2025-07-20"),
        ("2025-01-01", "2025-03-31", "2025-04-20"),
    ]
    rows = [
        {
            "metric": "dilutedEps",
            "unit": "USD/shares",
            "value": 1.25,
            "periodStart": start,
            "periodEnd": end,
            "filed": filed,
        }
        for start, end, filed in periods
    ]
    sec = {"ticker": "ABC", "asOf": "2025-12-31", "rows": rows}
    price = {
        "symbol": "ABC",
        "currency": "USD",
        "as_of": "2026-02-16",
        "bars": [{"close": 40.0}],
    }
    result = trailing_eps(price, sec)
    assert result is not None
    assert result["eps"] == 5
    assert result["ratio"] == 8
    assert trailing_eps({**price, "as_of": "2026-02-12"}, sec) is None
    assert trailing_eps({**price, "currency": "KRW"}, sec) is None
    assert trailing_eps({**price, "symbol": "XYZ"}, sec) is None
    rows[1]["periodStart"] = "2025-07-02"
    assert trailing_eps(price, sec) is None


def test_explicit_segment_axis_and_same_filing_period():
    filing = {
        "reportDate": "2025-12-31",
        "filingDate": "2026-02-15",
        "accessionNo": "0001045810-26-000001",
    }
    fact = {
        "localName": "Revenues",
        "conceptQName": "{http://fasb.org/us-gaap/2025}Revenues",
        "dimensions": [
            {
                "dimension": "{http://fasb.org/us-gaap/2025}StatementBusinessSegmentsAxis",
                "member": "{https://example.com}ConsumerBusinessMember",
                "kind": "explicit",
            }
        ],
        "normalizationStatus": "ok",
        "normalizedValue": "4000",
        "unit": {
            "numerator": ["{http://www.xbrl.org/2003/iso4217}USD"],
            "denominator": [],
        },
        "period": {"startDate": "2025-10-01", "endDate": "2025-12-31"},
    }
    assert (
        _segment_revenue([fact], filing, "0001045810")[0]["label"]
        == "Consumer Business"
    )
    assert (
        _segment_revenue(
            [fact, {**fact, "normalizedValue": "5000"}], filing, "0001045810"
        )
        == []
    )
    full_year = deepcopy(fact)
    full_year["period"]["startDate"] = "2025-01-01"
    assert _segment_revenue([full_year], filing, "0001045810") == []
