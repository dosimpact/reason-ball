import json

import httpx
import pytest
from graphrag_toolkit.lexical_graph.errors import ModelError

from domains.sec_modeling import model2, model2_topics
from domains.sec_modeling.contracts import ModelingRequest
from domains.sec_modeling.llm import OAuthExtractionLLM
from scripts import warm_sec_model2_extraction as warm_cli


def fixture_filing(accession="0000320193-26-000026"):
    return {
        "cik": "0000320193",
        "accessionNo": accession,
        "formType": "10-Q",
        "sourceHash": "b" * 64,
        "recentSp500": True,
    }


def test_warm_prepares_same_toolkit_cache_as_normal_path(tmp_path, monkeypatch):
    from graphrag_toolkit.lexical_graph import GraphRAGConfig, TenantId
    from graphrag_toolkit.lexical_graph.lexical_graph_index import (
        IndexingConfig,
        LexicalGraphIndex,
    )
    from graphrag_toolkit.lexical_graph.storage.graph.neo4j_graph_store import (
        Neo4jDatabaseClient,
    )
    from graphrag_toolkit.lexical_graph.storage.vector.vector_store import VectorStore

    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("SEC_BENCHMARK_USAGE_DIR", raising=False)
    monkeypatch.setenv("SEC_EXTRACTION_BASE_URL", "http://127.0.0.1:2890/v1")
    monkeypatch.setenv("SEC_MODEL2_EXTRACTION_THREADS", "8")
    monkeypatch.setenv("SEC_CLASSIFICATION_PROVIDER", "openai-decisions")
    fixture = fixture_filing()
    request = ModelingRequest(
        runId="warm-test",
        executionToken="not-used",
        cik=fixture["cik"],
        accessionNo=fixture["accessionNo"],
        sourceHash=fixture["sourceHash"],
        inputGenerationId="generation-1",
        metadata={"companyName": "Issuer"},
    )
    item = {
        "id": "item-1",
        "itemCode": "10",
        "title": "Unresolved staff comments",
        "contentHash": "local-hash",
        "text": "None. 42",
        "displayHtml": "<p>None.</p>",
    }

    class ReadOnly:
        def active(self, filing, stage):
            assert filing == request.filing_id and stage == 1
            return {"id": "generation-1", "sourceHash": fixture["sourceHash"]}

        def records(self, generation, kind):
            assert generation == "generation-1" and kind == "Item"
            return [item]

    graph = ReadOnly()
    monkeypatch.setattr(model2, "item_search_chunks", lambda item, name: ["None. 42"])
    calls = []

    def extraction_only(_self, prompt, **kwargs):
        calls.append((prompt.template, kwargs))
        if model2.PROPOSITIONS_PROMPT in prompt.template:
            return "No unresolved staff comments were reported."
        assert model2.TOPICS_PROMPT in prompt.template
        assert "Supply Chain and Operations" in kwargs["preferred_topics"]
        assert "Business Segment" in kwargs["preferred_entity_classifications"]
        statement = kwargs["text"]
        return f"topic: Regulation and Legal\nproposition: {statement}\n{statement}"

    def forbidden(*args, **kwargs):
        pytest.fail("Cache-only extraction attempted a Decisions or graph-build call")

    monkeypatch.setattr(OAuthExtractionLLM, "predict", extraction_only)
    monkeypatch.setattr(model2_topics, "request_decisions", forbidden)
    monkeypatch.setattr(LexicalGraphIndex, "extract_and_build", forbidden)
    assert model2.warm_lexical_extraction(request, graph) == 1
    assert GraphRAGConfig.extraction_num_threads_per_worker == 4
    assert len(calls) == 2
    assert len(list((tmp_path / "cache" / "llm").glob("*.txt"))) == 2

    monkeypatch.setattr(OAuthExtractionLLM, "predict", forbidden)

    def read_width(_self, cypher, _parameters, **kwargs):
        assert cypher.startswith("MATCH") and "sourceIdWidth" in cypher
        return [{"width": 32}]

    monkeypatch.setattr(Neo4jDatabaseClient, "_execute_query", read_width)
    monkeypatch.setattr(Neo4jDatabaseClient, "init", lambda *args, **kwargs: None)
    regular = LexicalGraphIndex(
        graph_store=Neo4jDatabaseClient(endpoint_url="bolt://localhost:7687"),
        vector_store=VectorStore(),
        tenant_id=TenantId("abc123"),
        indexing_config=IndexingConfig(
            chunking=None, extraction=model2._extraction_config(request)
        ),
    )
    model2_topics.SecPropositionTopicExtractor.replace_configured(
        regular.extraction_components
    )
    regular.extract(
        model2._item_nodes(request, item, ["None. 42"]), show_progress=False
    )
    assert len(calls) == 2


def test_manifest_journal_limits_new_work_and_rechecks_source(tmp_path, monkeypatch):
    first = fixture_filing()
    second = fixture_filing("0000320193-26-000027")
    outside = {**fixture_filing("0000320193-26-000028"), "recentSp500": False}
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"version": 1, "filings": [first, second, outside]}))
    digest, filings = warm_cli.load_manifest(manifest)
    assert filings == [first, second]

    class ReadOnly:
        def active_many(self, filings):
            return [
                {
                    **f,
                    "stages": {
                        "1": {
                            "sourceHash": f["sourceHash"],
                            "generationId": "first",
                            "searchableChunks": 2,
                        }
                    },
                }
                for f in filings
            ]

    def metadata(request):
        assert request.method == "GET"
        return httpx.Response(
            200, json={"items": [{**f, "companyName": "Issuer"} for f in filings]}
        )

    called = []
    graph = ReadOnly()

    def process(request, store):
        called.append(request.accessionNo)
        assert request.metadata["companyName"] == "Issuer" and store is graph
        return 2

    monkeypatch.setattr(warm_cli, "warm_lexical_extraction", process)
    with (
        httpx.Client(
            base_url="http://localhost", transport=httpx.MockTransport(metadata)
        ) as client,
        (tmp_path / "journal.ndjson").open("a+") as journal,
    ):
        for expected in (1, 1, 0):
            journal.seek(0)
            assert (
                warm_cli.run(digest, filings, journal, graph, client, limit=1)
                == expected
            )
        journal.seek(0)
        records = [json.loads(line) for line in journal]
    assert called == [first["accessionNo"], second["accessionNo"]]
    assert [record["status"] for record in records] == ["extraction-warmed"] * 2

    status = {
        **first,
        "stages": {"1": {"sourceHash": "changed", "generationId": "stale"}},
    }
    assert warm_cli.matching_source(status) is None
    status["stages"]["1"]["sourceHash"] = first["sourceHash"]
    assert warm_cli.matching_source(status) is None
    status["stages"]["1"]["searchableChunks"] = 0
    assert warm_cli.matching_source(status) == "stale"
    status["stages"]["2"] = {
        "sourceHash": first["sourceHash"],
        "inputGenerationId": "stale",
    }
    assert warm_cli.matching_source(status) is None


def test_warm_retries_only_proxy_capacity_errors(monkeypatch):
    delays = []
    monkeypatch.setattr(warm_cli, "sleep", delays.append)
    request = ModelingRequest(
        runId="warm-test",
        executionToken="unused",
        cik="0000320193",
        accessionNo="0000320193-26-000026",
    )
    calls = []

    def pending(request, graph):
        calls.append(request.filing_id)
        if len(calls) < 3:
            raise ModelError(
                "authentication failed (status=503): Too many concurrent requests"
            )
        return 3

    monkeypatch.setattr(warm_cli, "warm_lexical_extraction", pending)
    assert warm_cli.warm_with_capacity_retry(request, None) == 3
    assert delays == [20, 45]

    def unavailable(request, graph):
        raise ModelError("Expired OAuth token")

    monkeypatch.setattr(warm_cli, "warm_lexical_extraction", unavailable)
    with pytest.raises(ModelError, match="Expired OAuth token"):
        warm_cli.warm_with_capacity_retry(request, None)
    assert delays == [20, 45]
