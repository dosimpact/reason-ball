import sqlite3
from datetime import date, timedelta
from unittest.mock import Mock

import pytest

from domains.research_canvas import sec_alternative as source
from domains.research_canvas.lexical_store import LexicalStore


def sample():
    return dict(
        issuerId="cik:0000000007",
        filingId="0000000007-26-000001",
        filingDate=date.today().isoformat(),
        topic="배터리",
        topicId="product:battery",
        ticker="EX",
        excerpt="We make batteries.",
        evidenceClass="제품 언급",
        party=None,
        sourceUrl="https://www.sec.gov/Archives/edgar/data/7/test.htm",
        form="10-K",
        aiContextRequested=False,
    )


@pytest.mark.asyncio
async def test_persistence_and_atomic_failure(tmp_path, monkeypatch):
    store = LexicalStore(tmp_path / "pilot.sqlite")
    remote = Mock(return_value=([sample()], "searched"))
    monkeypatch.setattr(source, "_search", remote)
    saved = await source.filing_alternative("배터리", store=store)
    assert saved["indexModes"] == ["refreshed"]
    remote.side_effect = AssertionError("should read topic, not fetch")
    loaded = await source.filing_alternative(
        "배터리 공시를 확인", store=LexicalStore(store.path)
    )
    assert loaded["indexModes"] == ["stored"] and loaded["rows"] == saved["rows"]
    assert len(loaded["edges"]) == 3
    remote.side_effect = None
    remote.return_value = ([], "search_unavailable")
    fallback = await source.filing_alternative("배터리", store=store, refresh=True)
    assert fallback["rows"] == loaded["rows"] and "갱신 실패" in fallback["scopeNote"]
    assert not (await source.filing_alternative("리튬", store=store, offline=True))[
        "rows"
    ]
    assert not (
        await source.filing_alternative(
            "2020-01-01 기준 배터리", store=store, offline=True
        )
    )["rows"]
    assert not (
        await source.filing_alternative('"custom term"', store=store, offline=True)
    )["rows"]
    assert remote.call_count == 2


def test_index_partial_write_rollback_and_cutoff(tmp_path):
    store = LexicalStore(tmp_path / "pilot.sqlite")
    today = date.today()
    rows = [sample()]
    edges = source._graph(rows)
    assert store.update("scope", today, rows, "searched", edges)
    assert store.read("scope", today - timedelta(days=1)) is None
    with pytest.raises(sqlite3.IntegrityError):
        store.update(
            "scope",
            today,
            [dict(sample(), excerpt="modified")],
            "searched",
            edges + edges,
        )
    previous = store.read("scope", today)
    assert previous and previous[0] == rows
