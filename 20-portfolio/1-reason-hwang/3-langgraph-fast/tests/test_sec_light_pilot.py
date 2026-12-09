import pytest

from domains.sec_modeling import light_store
from scripts import sec_light_pilot as pilot


class SampleStore:
    def active_many(self, rows):
        return [
            {
                **row,
                "stages": {
                    "1": {
                        "sourceHash": row["sourceHash"],
                        "generationId": row["accessionNo"],
                        "searchableChunks": 1,
                    }
                },
            }
            for row in rows
        ]


def test_sample_has_ten_distinct_issuers_and_all_six_forms():
    records = [
        {
            "formType": form,
            "sourceHash": "x",
            "cik": str(index),
            "accessionNo": f"{index:02d}-{form}",
        }
        for form in pilot.STRATA
        for index in range(12)
    ]
    sample = pilot.select_sample(SampleStore(), records)
    assert len(sample) == len({row["cik"] for row in sample}) == 10
    plan = {
        "filings": sample,
        "profile": pilot.PROFILE,
        "manifestSha256": "digest",
        "model": pilot.structured_model(),
    }
    pilot.verify_plan(plan, "digest", records)
    with pytest.raises(ValueError, match="inconsistent"):
        pilot.verify_plan(plan, "other", records)
    with pytest.raises(ValueError, match="mismatched"):
        pilot.verify_plan(
            {**plan, "filings": [{**sample[0], "sourceHash": "stale"}, *sample[1:]]},
            "digest",
            records,
        )


def test_checkpointless_retry_reads_active_graph_and_skips_oauth(tmp_path, monkeypatch):
    class ExistingGraph:
        def close(self):
            pass

        def active(self, filing_id, stage):
            return {"id": str(stage)}

    row = {
        "cik": "1",
        "accessionNo": "sample",
        "formType": "8-K",
        "inputGenerationId": "1",
        "sourceHash": "hash",
        "chunks": 1,
    }
    chunks = [{"id": "chunk", "itemId": "item", "text": "proof"}]
    monkeypatch.setattr(pilot, "GraphStore", ExistingGraph)
    monkeypatch.setattr(
        pilot, "inputs", lambda *_: ({"ticker": "S", "filed": "2026-01-01"}, chunks)
    )
    monkeypatch.setattr(
        pilot,
        "extract_facts",
        lambda *_: pytest.fail("OAuth called for active generation"),
    )
    monkeypatch.setattr(pilot, "financial_facts", lambda *_: ([], 0))
    monkeypatch.setattr(
        light_store,
        "active_light",
        lambda s, f, stage: {"id": str(stage), "recordCount": 1},
    )
    monkeypatch.setattr(light_store, "light_xbrl_facts", lambda *_: [])
    monkeypatch.setattr(
        light_store,
        "light_facts_for_chunks",
        lambda *_: [
            {
                "chunkId": "chunk",
                "itemId": "item",
                "start": 0,
                "end": 5,
                "quote": "proof",
                "sourceUrl": "https://www.sec.gov",
                "factId": "f",
                "subject": "s",
                "predicate": "p",
                "object": "o",
                "topic": "t",
            }
        ],
    )

    def publish(_store, *, stage, **options):
        assert stage == 3
        return "3"

    monkeypatch.setattr(light_store, "publish_light", publish)
    report = pilot.process_filing(row, "http://localhost", tmp_path)
    assert report["reusedPublication"] and report["batches"] == 0
    assert report["lexicalFacts"] == report["verifiedEvidence"] == 1
