import json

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


@pytest.mark.parametrize("checkpoint", ["active", "stale", "matching"])
def test_resume_reuses_only_active_publication_or_matching_checkpoint(
    tmp_path, monkeypatch, checkpoint
):
    heads = {"2": {"id": "2", "recordCount": 1}} if checkpoint == "active" else {}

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
    extraction = {
        "facts": [],
        "batches": 1,
        "proposed": 0,
        "accepted": 0,
        "rejected": 0,
    }
    key = ["filing:1:sample", "hash", "1", pilot.PROFILE, pilot.structured_model()]
    cache = tmp_path / "sample.extraction.json"
    if checkpoint != "active":
        saved_key = [*key]
        if checkpoint == "stale":
            saved_key[2] = "old-generation"
        pilot.save_json(cache, {"key": saved_key, "result": extraction})
    monkeypatch.setattr(pilot, "GraphStore", ExistingGraph)
    monkeypatch.setattr(
        pilot, "inputs", lambda *_: ({"ticker": "S", "filed": "2026-01-01"}, chunks)
    )
    def extract(ticker, input_chunks):
        assert checkpoint == "stale"
        assert (ticker, input_chunks) == ("S", chunks)
        return extraction

    monkeypatch.setattr(pilot, "extract_facts", extract)
    monkeypatch.setattr(pilot, "financial_facts", lambda *_: ([], 0))
    monkeypatch.setattr(
        light_store,
        "active_light",
        lambda s, f, stage: heads.get(str(stage)),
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
        assert stage == 3 or checkpoint != "active"
        heads[str(stage)] = {"id": str(stage)}
        return str(stage)

    monkeypatch.setattr(light_store, "publish_light", publish)
    if checkpoint != "active":
        monkeypatch.setattr(pilot, "verify_lexical", lambda *_: (0, 0))
    report = pilot.process_filing(row, "http://localhost", tmp_path)
    assert report["reusedPublication"] == (checkpoint == "active")
    assert report["usedCheckpoint"] == (checkpoint == "matching")
    if checkpoint == "active":
        assert report["batches"] == 0
        assert report["lexicalFacts"] == report["verifiedEvidence"] == 1
    else:
        assert json.loads(cache.read_text()) == {"key": key, "result": extraction}
