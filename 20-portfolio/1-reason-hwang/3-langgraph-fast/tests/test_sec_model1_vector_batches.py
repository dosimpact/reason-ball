from types import SimpleNamespace

import pytest

from domains.sec_modeling import model1


@pytest.fixture
def document_fixture(monkeypatch):
    chunk_counts = {"1.01": 3, "2.01": 0, "5.02": 33, "9.01": 5}
    events = []

    def parsed_document(*_):
        return {
            "nodes": [
                {
                    "key": {"id": f"item-{code}"},
                    "labels": ["Item"],
                    "properties": {
                        "id": f"item-{code}",
                        "itemCode": code,
                        "displayHtml": "<p>Item text</p>" * 30,
                        "text": "Item text" * 30,
                    },
                }
                for code in chunk_counts
            ],
            "relationships": [],
            "summary": {
                "excludedBeforeFirstItemCharacters": 0,
                "excludedTrailingCharacters": 0,
            },
        }

    def persist_vectors(_store, _generation, _filing, _kind, nodes):
        events.append(
            (
                "vectors",
                [
                    (node.node_id, node.text, node.metadata.copy())
                    for node in nodes
                ],
            )
        )

    monkeypatch.setattr(model1, "parse_filing_document", parsed_document)
    monkeypatch.setattr(
        model1,
        "item_search_chunks",
        lambda item, _issuer: [
            f"{item['itemCode']} chunk {ordinal}"
            for ordinal in range(chunk_counts[item["itemCode"]])
        ],
    )
    monkeypatch.setattr(model1, "save_document_vectors", persist_vectors)
    monkeypatch.setattr(
        model1,
        "Neo4jWriter",
        lambda: SimpleNamespace(
            write_graph=lambda _: events.append(("graph", None)), close=lambda: None
        ),
    )

    request = SimpleNamespace(
        metadata={},
        sourceHtml="<html></html>",
        cik="0000000001",
        accessionNo="0000000001-25-000001",
        filing_id="filing:0000000001:0000000001-25-000001",
    )

    def build(cancelled=lambda: False):
        return model1.build_document(
            request,
            "generation",
            None,
            lambda **values: events.append(("progress", values)),
            cancelled,
        )

    return build, events, chunk_counts


@pytest.mark.parametrize(
    ("enable_packing", "document_batch_size", "item_chunks", "expected_batch_sizes"),
    [
        (False, "16", 33, [3, 32, 1, 5]),
        (True, "32", 33, [32, 9]),
        (True, "64", 33, [41]),
        (True, "128", 129, [128, 9]),
    ],
)
def test_model1_vector_batches_keep_item_order_and_progress(
    document_fixture, monkeypatch, enable_packing, document_batch_size, item_chunks,
    expected_batch_sizes,
):
    build, events, chunk_counts = document_fixture
    chunk_counts["5.02"] = item_chunks
    monkeypatch.setenv("SEC_OLLAMA_DOCUMENT_BATCH_SIZE", document_batch_size)
    if enable_packing:
        monkeypatch.setenv("SEC_MODEL1_CROSS_ITEM_BATCHING", "1")
    else:
        monkeypatch.delenv("SEC_MODEL1_CROSS_ITEM_BATCHING", raising=False)

    assert build()["chunks"] == sum(chunk_counts.values())
    assert [len(payload) for kind, payload in events if kind == "vectors"] == (
        expected_batch_sizes
    )
    assert events[-1] == ("graph", None)

    written = []
    completions = []
    for event, payload in events:
        if event == "vectors":
            written.extend(payload)
        elif event == "progress":
            code = payload["itemCode"]
            completions.append(code)
            assert payload["completed"] == len(completions)
            assert payload["total"] == len(chunk_counts)
            assert sum(meta["itemCode"] == code for _, _, meta in written) == (
                chunk_counts[code]
            )

    assert completions == list(chunk_counts)
    assert written == [
        (
            f"item-{code}:{ordinal}",
            f"{code} chunk {ordinal}",
            {"itemId": f"generation:item-{code}", "itemCode": code},
        )
        for code, count in chunk_counts.items()
        for ordinal in range(count)
    ]


def test_model1_cancellation_leaves_pending_items_unwritten(
    document_fixture, monkeypatch
):
    build, events, _chunk_counts = document_fixture
    monkeypatch.setenv("SEC_MODEL1_CROSS_ITEM_BATCHING", "1")

    with pytest.raises(InterruptedError, match="Execution cancelled"):
        build(cancelled=lambda: any(event == "vectors" for event, _ in events))

    assert [event for event, _ in events] == ["vectors", "progress", "progress"]
    assert [payload["itemCode"] for event, payload in events if event == "progress"] == [
        "1.01",
        "2.01",
    ]


def test_model1_can_write_compressed_items_after_chunking(document_fixture, monkeypatch):
    build, events, chunk_counts = document_fixture
    written = []
    monkeypatch.setenv("SEC_MODELING_COMPRESS_ITEMS", "1")
    monkeypatch.setattr(
        model1,
        "Neo4jWriter",
        lambda: SimpleNamespace(write_graph=written.append, close=lambda: None),
    )

    assert build()["chunks"] == sum(chunk_counts.values())
    assert any(event == "vectors" for event, _ in events)
    for node in written[0]["nodes"]:
        properties = node["properties"]
        assert isinstance(properties["displayHtmlZlib"], bytes)
        assert isinstance(properties["textZlib"], bytes)
        assert "displayHtml" not in properties and "text" not in properties
