from copy import deepcopy

import pytest

from domains.research_canvas import data

CIK = "0001045810"
# NVIDIA Note 13, SEC 10-Q: 0001045810-26-000075, three months ended July 26, 2026 and July 27, 2025.
FILING = {
    "formType": "10-Q",
    "reportDate": "2026-07-26",
    "filingDate": "2026-08-26",
    "accessionNo": "0001045810-26-000075",
}
GAAP = "{http://fasb.org/us-gaap/2026}"
ISSUER = "{http://www.nvidia.com/20260726}"
QUALIFIER = {
    "kind": "explicit",
    "dimension": "{http://fasb.org/srt/2026}ConsolidationItemsAxis",
    "member": GAAP + "OperatingSegmentsMember",
}
COMPUTE = "ComputeAndNetworkingSegmentMember"
GRAPHICS = "GraphicsSegmentMember"
CURRENT = ("2026-04-27", "2026-07-26")
COMPARATIVE = ("2025-04-28", "2025-07-27")


def _revenue(member: str, period: tuple[str, str], value: int) -> dict:
    return {
        "localName": "Revenues",
        "conceptQName": GAAP + "Revenues",
        "normalizationStatus": "ok",
        "normalizedValue": str(value),
        "unit": {"numerator": ["{http://www.xbrl.org/2003/iso4217}USD"], "denominator": []},
        "period": {"startDate": period[0], "endDate": period[1], "periodType": "duration"},
        "dimensions": [
            {**QUALIFIER},
            {"kind": "explicit", "dimension": GAAP + "StatementBusinessSegmentsAxis", "member": ISSUER + member},
        ],
    }


def _current_report_facts() -> list[dict]:
    return [
        _revenue(COMPUTE, CURRENT, 88_299_000_000),
        _revenue(GRAPHICS, CURRENT, 7_922_000_000),
        _revenue(COMPUTE, COMPARATIVE, 41_331_000_000),
        _revenue(GRAPHICS, COMPARATIVE, 5_412_000_000),
        _revenue(COMPUTE, ("2026-01-26", "2026-07-26"), 162_850_000_000),
        _revenue(GRAPHICS, ("2026-01-26", "2026-07-26"), 14_987_000_000),
        _revenue(COMPUTE, ("2025-01-27", "2025-07-27"), 80_920_000_000),
        _revenue(GRAPHICS, ("2025-01-27", "2025-07-27"), 9_885_000_000),
    ]


def test_quarterly_segments_preserve_source_comparatives_and_exclude_other_contexts():
    facts = _current_report_facts()
    product = _revenue("DataCenterMember", CURRENT, 1)
    product["dimensions"] = [
        {"kind": "explicit", "dimension": GAAP + "ProductOrServiceAxis", "member": ISSUER + "DataCenterMember"},
    ]
    incorrect_contexts = [
        [{**QUALIFIER, "member": GAAP + "ConsolidatedEntitiesMember"}],
        [{**QUALIFIER, "dimension": ISSUER + "ConsolidationItemsAxis"}],
        [{**QUALIFIER, "kind": "typed"}],
        [QUALIFIER, {"kind": "explicit", "dimension": GAAP + "GeographicalAxis", "member": GAAP + "UnitedStatesMember"}],
    ]
    for dimensions in incorrect_contexts:
        invalid = _revenue("InvalidMember", CURRENT, 2)
        invalid["dimensions"] = [*dimensions, invalid["dimensions"][1]]
        facts.append(invalid)

    facts.append(_revenue(COMPUTE, ("2026-01-26", "2026-04-26"), 3))
    facts.append(product)
    original = deepcopy(facts)
    reports = {}
    data._keep_quarterly_segment_reports(reports, facts, FILING, CIK)
    rows = [row for period in sorted(reports) for row in reports[period][1]]
    assert [(row["periodStart"], row["periodEnd"], row["member"], row["value"], row["periodRole"]) for row in rows] == [
        (*COMPARATIVE, COMPUTE, 41_331_000_000, "comparative"),
        (*COMPARATIVE, GRAPHICS, 5_412_000_000, "comparative"),
        (*CURRENT, COMPUTE, 88_299_000_000, "reported"),
        (*CURRENT, GRAPHICS, 7_922_000_000, "reported"),
    ]
    assert {row["axis"] for row in rows} == {"StatementBusinessSegmentsAxis"}
    assert {row["unit"] for row in rows} == {"USD"}
    assert {row["reportDate"] for row in rows} == {FILING["reportDate"]}
    assert {row["filed"] for row in rows} == {FILING["filingDate"]}
    assert {row["form"] for row in rows} == {"10-Q"}
    assert {row["filingUrl"] for row in rows} == {
        "https://www.sec.gov/Archives/edgar/data/1045810/000104581026000075/0001045810-26-000075-index.htm",
    }
    assert facts == original


@pytest.mark.asyncio
async def test_sec_response_uses_one_filing_per_quarter_and_keeps_generic_segments(monkeypatch):
    previous = {
        "formType": "10-Q",
        "reportDate": COMPARATIVE[1],
        "filingDate": "2025-08-27",
        "accessionNo": "0001045810-25-000100",
    }
    product = _revenue("DataCenterMember", CURRENT, 1)
    product["dimensions"] = [
        {"kind": "explicit", "dimension": GAAP + "ProductOrServiceAxis", "member": ISSUER + "DataCenterMember"},
    ]
    consolidated = _revenue("", CURRENT, 96_221_000_000)
    consolidated["dimensions"] = []
    facts = {
        FILING["accessionNo"]: [*_current_report_facts(), product, consolidated],
        previous["accessionNo"]: [
            _revenue(COMPUTE, COMPARATIVE, 1),
            _revenue("LegacySegmentMember", COMPARATIVE, 2),
        ],
    }

    class StoredFilings:
        async def companies_by_ticker(self, ticker):
            return {"items": [{"ticker": ticker, "cik": CIK, "name": "NVIDIA"}]}

        async def filings(self, cik, **kwargs):
            return {"items": [] if kwargs.get("form") == "10-K" else [previous, FILING]}

        async def content(self, cik, accession):
            return accession

    monkeypatch.setattr(data, "SecClient", StoredFilings)
    monkeypatch.setattr(data, "extract", lambda accession, _: {"facts": facts[accession]})
    result = await data.read_sec("NVDA", overview=True)

    assert result["rows"][0]["value"] == 96_221_000_000
    assert result["annualSegments"] == []
    assert [(row["axis"], row["member"]) for row in result["segments"]] == [("ProductOrServiceAxis", "DataCenterMember")]
    assert [(row["member"], row["value"]) for row in result["quarterlySegments"]] == [
        (COMPUTE, 41_331_000_000), (GRAPHICS, 5_412_000_000),
        (COMPUTE, 88_299_000_000), (GRAPHICS, 7_922_000_000),
    ]
    assert {row["reportDate"] for row in result["quarterlySegments"]} == {FILING["reportDate"]}
