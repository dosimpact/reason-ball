import pytest

from graph.agents.research_canvas_agent.schemas import ClosingPriceQuery
from graph.agents.research_canvas_agent.tools.research.peer_multiples import (
    peer_multiples,
)

_DAY = "2025-12-12"


def _company(symbol, issuer, *, sales=400e6, shares=50e6):
    folder = f"https://www.sec.gov/Archives/edgar/data/{issuer}/000000000125000012"
    rows = [
        {
            "start": start,
            "end": end,
            "filed": filed,
            "sales": sales / 4,
            "links": [f"{folder}/quarter-{quarter}.htm"],
        }
        for quarter, (start, end, filed) in enumerate(
            (
                ("2024-10-01", "2024-12-31", "2025-01-30"),
                ("2025-01-01", "2025-03-31", "2025-05-08"),
                ("2025-04-01", "2025-06-30", "2025-08-04"),
                ("2025-07-01", "2025-09-30", "2025-10-31"),
            ),
            1,
        )
    ]
    return {
        "symbol": symbol,
        "rows": rows,
        "stale": False,
        "audit": {},
        "shares": 99e6,  # Deliberately different from actual outstanding common stock.
        "share_basis": {
            "basis": "cover",
            "shares": shares,
            "asOf": "2025-10-28",
            "filed": "2025-10-31",
            "url": f"{folder}/quarter-4.htm",
        },
        "link": f"https://data.sec.gov/api/xbrl/companyfacts/CIK{issuer:010}.json",
    }


@pytest.mark.asyncio
async def test_peer_ps_uses_same_dates_raw_prices_and_disclosed_spot_shares_once():
    calls = []

    async def read(query):
        calls.append(query)
        return {
            "symbol": "ABC",
            "currency": "USD",
            "auto_adjust": False,
            "bars": [{"time": _DAY, "close": 10.0}],
        }

    primary = _company("XYZ", 123)
    peer = _company("ABC", 333, sales=500e6, shares=40e6)
    notes, sources = await peer_multiples(
        [primary, peer], {"time": _DAY, "close": 8.0}, read
    )
    assert calls == [ClosingPriceQuery(ticker="ABC", count=2)]
    assert "XYZ P/S 1.000배" in notes[0] and "50,000,000주" in notes[0]
    assert "ABC P/S 0.800배" in notes[1] and "40,000,000주" in notes[1]
    assert any("ABC 대비 +25.0%" in n for n in notes)
    for n in notes[:2]:
        assert _DAY in n and "2025-10-28" in n and "2024-10-01~2025-09-30" in n
    assert len(sources) == 6 and all(url.startswith("https://") for _, url in sources)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "bad", ["shares", "filing", "period", "too_recent", "exact_date", "sales_currency"]
)
async def test_rejects_unverified_share_denominator_and_noncomparable_period_before_read(
    bad,
):
    async def unwarranted(_):
        pytest.fail(
            "An uncomparable candidate should not trigger a price provider call"
        )

    primary, peer = _company("XYZ", 123), _company("ABC", 333)
    if bad == "shares":
        peer.pop("share_basis")
    elif bad == "filing":
        peer["share_basis"]["url"] = primary["share_basis"]["url"]
    elif bad == "period":
        peer["rows"][-1]["end"] = "2025-09-29"
    elif bad == "too_recent":
        peer["share_basis"]["filed"] = "2025-12-15"
    elif bad == "sales_currency":
        peer["rows"][-1]["unit"] = "KRW"
    result, sources = await peer_multiples(
        [primary, peer],
        {"time": _DAY, "close": 8.0},
        unwarranted,
        exact_share_date=bad == "exact_date",
    )
    assert not sources and "비교 보류" in " ".join(result)
    assert not any("배 ·" in note for note in result)


@pytest.mark.asyncio
@pytest.mark.parametrize("case", ["currency", "date", "adjusted", "partial", "symbol"])
async def test_mixed_market_input_cannot_publish_peer_comparison(case):
    async def read(query):
        return {
            "symbol": "WRONG" if case == "symbol" else query.ticker,
            "currency": "KRW" if case == "currency" else "USD",
            "auto_adjust": case == "adjusted",
            "bars": [
                {
                    "time": "2025-12-11" if case == "date" else _DAY,
                    "close": 8,
                    "partial": case == "partial",
                }
            ],
        }

    primary, peer = _company("XYZ", 123), _company("ABC", 333)
    notes, sources = await peer_multiples(
        [primary, peer], {"time": _DAY, "close": 8.0}, read
    )
    assert not sources and any("ABC P/S 보류" in n for n in notes)
    assert not any("ABC P/S 1.000배" in n for n in notes)


@pytest.mark.asyncio
async def test_partial_comparison_keeps_verified_peer_if_other_peer_is_unavailable():
    async def read(query):
        if query.ticker == "ERR":
            raise TimeoutError
        return {
            "symbol": query.ticker,
            "currency": "USD",
            "auto_adjust": False,
            "bars": [{"time": _DAY, "close": 9}],
        }

    notes, links = await peer_multiples(
        [_company("XYZ", 123), _company("ABC", 333), _company("ERR", 878)],
        {"time": _DAY, "close": 8.0},
        read,
    )
    assert any("ABC P/S 1.125배" in note for note in notes)
    assert any("ERR P/S 보류" in note for note in notes)
    assert len(links) == 6 and all("ERR" not in label for label, _ in links)
