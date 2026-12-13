"""Verify SEC cover counts, scoped attribution and independent SBC sensitivity."""

import pytest

from domains.research_canvas import cash_flow as cf
from domains.research_canvas.share_basis import select_share_basis


def _fact(name, context, value, *, unit="shares", scale=0, sign=""):
    return (
        f'<ix:nonfraction contextref="{context}" unitref="{unit}" name="{name}" '
        f'scale="{scale}" sign="{sign}">{value}</ix:nonfraction>'
    )


def _context(key, day, member="", *, cid="0000000123", axis="us-gaap:StatementClassOfStockAxis"):
    dimensions = (
        f'<xbrli:segment><xbrldi:explicitmember dimension="{axis}">us-gaap:{member}'
        '</xbrldi:explicitmember></xbrli:segment>' if member else ""
    )
    return (
        f'<xbrli:context id="{key}"><xbrli:entity>'
        f'<xbrli:identifier scheme="http://www.sec.gov/CIK">{cid}</xbrli:identifier>{dimensions}'
        f'</xbrli:entity><xbrli:period><xbrli:instant>{day}</xbrli:instant>'
        '</xbrli:period></xbrli:context>'
    )


_COVER = "dei:EntityCommonStockSharesOutstanding"
_BALANCE = "us-gaap:CommonStockSharesOutstanding"
_PERIOD = "2025-06-30"
_UNIT = (
    '<xbrli:unit id="shares"><xbrli:measure>xbrli:shares</xbrli:measure></xbrli:unit>'
    '<xbrli:unit id="dollars"><xbrli:measure>iso4217:USD</xbrli:measure></xbrli:unit>'
)


def _basis(segments, cutoff="2025-08-10"):
    return select_share_basis(
        "<body>" + _UNIT + "".join(segments) + "</body>",
        cik="123", reporting_end=_PERIOD, filed="2025-08-07", cutoff=cutoff,
    )


def test_same_date_common_classes_sum_and_exclude_treasury_preferred_or_unrelated_contexts():
    basis = _basis([
        _context("a", "2025-07-31", "CommonClassAMember"),
        _context("b", "2025-07-31", "CommonClassBMember"),
        _context("c", "2025-07-31", "PreferredClassCMember"),
        _context("segment", "2025-07-31", "BusinessMember", axis="us-gaap:SegmentAxis"),
        _context("elsewhere", "2025-07-31", cid="0000000321"),
        _context("future", "2025-09-02"),
        _fact(_COVER, "a", "30,100,000"),
        _fact(_COVER, "b", "1.2", scale=6),
        _fact(_COVER, "c", "3,000,000"),
        _fact("us-gaap:TreasuryStockShares", "a", "2,100"),
        _fact(_COVER, "segment", "7,000"),
        _fact(_COVER, "elsewhere", "2,000"),
        _fact(_COVER, "future", "50,000,000"),
    ])
    assert basis == {
        "shares": 31_300_000, "asOf": "2025-07-31", "basis": "coverClassSum",
        "classes": {"CommonClassAMember": 30_100_000, "CommonClassBMember": 1_200_000},
    }


def test_point_in_time_aggregate_can_use_us_gaap_and_excludes_issued_and_money():
    basis = _basis([
        _context("a", _PERIOD), _fact(_BALANCE, "a", "53", scale=6),
        _fact(_BALANCE, "a", "180", unit="dollars", scale=6),
        _fact("us-gaap:CommonStockSharesIssued", "a", "98", scale=6),
    ])
    assert basis == {"shares": 53_000_000, "asOf": _PERIOD, "basis": "balanceSheet", "classes": {}}


def test_cover_incomplete_classes_and_conflicting_total_require_fallback():
    same_day = "2025-07-31"
    paid = [
        _context("a", same_day, "CommonClassAMember"),
        _context("b", same_day, "CommonClassBMember"),
        _context("cSnapshot", _PERIOD, "CommonClassCMember"),
        _fact(_COVER, "a", "30"), _fact(_COVER, "b", "17"),
    ]
    assert _basis([*paid, _fact(_BALANCE, "cSnapshot", "23")]) is None
    assert _basis([*paid, _context("total", same_day), _fact(_COVER, "total", "51")]) is None
    assert _basis(paid, cutoff="2025-08-06") is None


def _example_with_share_evidence():
    rows = []
    for begin, end in (("01-01", "03-31"), ("04-01", "06-30"), ("07-01", "09-30"), ("10-01", "12-31")):
        rows.append({
            "start": "2025-" + begin, "end": "2025-" + end, "filed": "2025-" + end,
            "cfo": 55e6, "capex": 25e6, "fcf": 30e6, "sales": 250e6, "sbc": 7e6, "links": [],
        })
    return {
        "symbol": "XYZ", "shares": 55e6, "debt": 10e6, "short": 0, "cash": 5e6,
        "rows": rows, "stale": False, "audit": {},
        "share_basis": {
            "shares": 50_000_000, "asOf": "2026-01-15", "filed": "2026-02-11", "basis": "coverClassSum",
            "url": "https://www.sec.gov/Archives/edgar/data/123/example.htm",
            "classes": {"CommonClassAMember": 45_000_000, "CommonClassBMember": 5_000_000},
        },
    }


def test_scenarios_use_point_in_time_shares_and_check_sbc_as_a_separate_case():
    issuer = _example_with_share_evidence()
    models, notes = cf.scenarios(issuer, None)
    assert all(model["inputs"]["shares"] == 50_000_000 for model in models)
    assert all(model["inputs"]["fcff"] == 120e6 for model in models)
    text = " ".join(notes)
    assert "50,000,000주" in text and "클래스 A 45,000,000주" in text and "2026-02-11" in text
    assert "초기 FCFF 92.00백만" in text and "동일한 주식 수" in text
    issuer["share_basis"] = None
    fallback, notes = cf.scenarios(issuer, None)
    assert all(model["inputs"]["shares"] == 55e6 for model in fallback)
    assert "희석 가중평균 55.00백만 주" in " ".join(notes)


def test_missing_sbc_does_not_modify_first_party_base_cash_flow():
    issuer = _example_with_share_evidence()
    issuer["rows"][-1]["sbc"] = None
    models, notes = cf.scenarios(issuer, None)
    assert all(model["inputs"]["fcff"] == 120e6 for model in models)
    assert "별도 민감도를 보류" in " ".join(notes)
