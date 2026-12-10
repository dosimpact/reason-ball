from copy import deepcopy
from datetime import date

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from domains.research_canvas.data import _segment_revenue, trailing_eps


@pytest.mark.parametrize("annual_published", [False, True])
def test_dart_overview_uses_latest_available_period(monkeypatch, annual_published):
    from domains.research_canvas import data
    from server.research_canvas.router import router

    class FilingSeason(date):
        @classmethod
        def today(cls):
            return cls(2026, 3, 15)

    reports = {
        ("2025", "11014"): ("91,000", "20251114000001"),
        ("2024", "11011"): ("300,000", "20250314000001"),
    }
    if annual_published:
        reports["2025", "11011"] = ("320,000", "20260314000001")

    def dart_response(request):
        assert request.url.path == "/api/dart/fnlttSinglAcntAll.json"
        assert request.url.params["fs_div"] == "CFS"
        report = reports.get((request.url.params["bsns_year"], request.url.params["reprt_code"]))
        if report is None:
            return httpx.Response(200, json={"status": "013"})
        amount, receipt = report
        return httpx.Response(200, json={"status": "000", "list": [{
            "account_id": "ifrs-full_Revenue", "thstrm_amount": amount,
            "rcept_no": receipt, "sj_div": "IS", "currency": "KRW",
        }]})

    async_client = httpx.AsyncClient
    monkeypatch.setattr(data, "date", FilingSeason)
    monkeypatch.setattr(data.httpx, "AsyncClient", lambda **kwargs: async_client(
        transport=httpx.MockTransport(dart_response), **kwargs,
    ))
    app = FastAPI()
    app.include_router(router, prefix="/research-canvas/data")
    with TestClient(app) as client:
        response = client.get("/research-canvas/data/sec", params={
            "ticker": "005930.KS", "overview": "true",
        })
    assert response.status_code == 200
    result = response.json()
    latest = result["latestResults"][0]
    assert result["asOf"] == latest["periodEnd"] == (
        "2025-12-31" if annual_published else "2025-09-30"
    )
    assert latest["value"] == (320000 if annual_published else 91000)
    assert latest["form"] == ("연간 실적" if annual_published else "분기 실적")
    assert [row["periodEnd"] for row in result["annualFinancials"]] == (
        ["2024-12-31", "2025-12-31"] if annual_published else ["2024-12-31"]
    )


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


def test_annual_segment_comparatives_use_business_axis_and_full_years():
    filing = {
        "reportDate": "2025-12-31",
        "filingDate": "2026-02-01",
        "accessionNo": "0001045810-26-000001",
    }
    item = {
        "localName": "Revenues",
        "conceptQName": "{http://fasb.org/us-gaap/2025}Revenues",
        "dimensions": [
            {
                "dimension": "StatementBusinessSegmentsAxis",
                "member": "GraphicsMember",
                "kind": "explicit",
            }
        ],
        "normalizationStatus": "ok",
        "normalizedValue": "23",
        "unit": {
            "numerator": ["{http://www.xbrl.org/2003/iso4217}USD"],
            "denominator": [],
        },
        "period": {"startDate": "2024-01-01", "endDate": "2024-12-31"},
    }
    item["dimensions"].append(
        {
            "dimension": "ConsolidationItemsAxis",
            "member": "OperatingSegmentsMember",
            "kind": "explicit",
        }
    )
    other = deepcopy(item)
    other["dimensions"][0]["dimension"] = "GeographicalAxis"
    values = _segment_revenue([item, other], filing, "0001045810", annual=True)
    assert [(v["label"], v["periodEnd"], v["value"]) for v in values] == [
        ("Graphics", "2024-12-31", 23)
    ]


def test_annual_companyfacts_margin_and_null_if_missing():
    from domains.research_canvas.data import _annual_financials

    fact = {
        "form": "10-K",
        "filed": "2026-02-01",
        "start": "2025-01-01",
        "end": "2025-12-31",
        "accn": "0001045810-26-000001",
        "val": 100,
    }
    previous = {**fact, "start": "2024-01-01", "end": "2024-12-31", "val": 0}
    quarterly = {**fact, "start": "2025-10-01", "val": 27}
    annual = _annual_financials(
        {
            "Revenues": {"units": {"USD": [fact, previous, quarterly]}},
            "OperatingIncomeLoss": {"units": {"USD": [{**fact, "val": 25}]}},
        },
        "0001045810",
    )
    assert [r["operatingMarginPct"] for r in annual] == [None, 25]
    assert annual[1]["revenue"] == 100
    assert annual[1]["filingUrl"].endswith("0001045810-26-000001-index.htm")
