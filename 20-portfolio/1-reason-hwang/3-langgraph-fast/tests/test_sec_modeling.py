import asyncio
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from domains.sec_modeling.contracts import ModelingRequest, SearchRequest
from domains.sec_modeling.search import evidence, search
from server.routers import sec_modeling
from server.routers.sec_modeling import router


@pytest.mark.asyncio
async def test_run_stream_sends_blank_keepalive_before_delayed_event(monkeypatch):
    queue = asyncio.Queue()
    monkeypatch.setattr(sec_modeling.runtime, "launch", lambda stage, body: queue)
    monkeypatch.setattr(sec_modeling, "KEEPALIVE_INTERVAL_SECONDS", 0.001)
    request = ModelingRequest(
        runId="r",
        executionToken="t",
        cik="0000320193",
        accessionNo="0000320193-26-000026",
    )
    response = await sec_modeling.create_run(2, request)
    assert response.media_type == "application/x-ndjson"
    stream = response.body_iterator
    assert await anext(stream) == "\n"
    event = {"type": "completed"}
    queue.put_nowait(event)
    queue.put_nowait(None)
    assert await anext(stream) == json.dumps(event) + "\n"
    with pytest.raises(StopAsyncIteration):
        await anext(stream)


@pytest.mark.parametrize("failure", ["construction", "initialization", "cleanup"])
@pytest.mark.asyncio
async def test_run_stream_terminates_when_graph_lifecycle_fails(failure, monkeypatch):
    class Graph:
        def __init__(self):
            if failure == "construction":
                raise RuntimeError("driver creation failed")

        def initialize(self):
            if failure == "initialization":
                raise RuntimeError("driver initialization failed")

        def run_state(self, _run_id):
            return {"status": "SUCCEEDED", "generationId": "published"}

        def finish_failed(self, *_args):
            raise RuntimeError("failure persistence failed")

        def close(self):
            raise RuntimeError("driver close failed")

    monkeypatch.setattr(sec_modeling.runtime, "GraphStore", Graph)
    request = ModelingRequest(
        runId="graph-lifecycle",
        executionToken="t",
        cik="0000320193",
        accessionNo="0000320193-26-000026",
    )
    response = await sec_modeling.create_run(1, request)
    stream = aiter(response.body_iterator)
    line = await asyncio.wait_for(anext(stream), timeout=1)
    assert isinstance(line, str)
    event = json.loads(line)
    with pytest.raises(StopAsyncIteration):
        await asyncio.wait_for(anext(stream), timeout=1)
    assert event["runId"] == "graph-lifecycle"
    if failure == "cleanup":
        assert event["type"] == "completed"
        assert event["generationId"] == "published"
    else:
        assert event["type"] == "error"
        assert event["code"] == "FAILED"
        assert event["message"] == "Modeling failed: RuntimeError"
    assert "graph-lifecycle" not in sec_modeling.runtime._cancel


def test_service_key(monkeypatch):
    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as client:
        monkeypatch.delenv("SEC_MODELING_KEY", raising=False)
        assert (
            client.post(
                "/api/sec-analysis/search", json={"query": "q", "filingIds": ["a"]}
            ).status_code
            == 503
        )
        monkeypatch.setenv("SEC_MODELING_KEY", "private-test")
        assert (
            client.post(
                "/api/sec-analysis/search", json={"query": "q", "filingIds": ["a"]}
            ).status_code
            == 401
        )
        assert (
            client.post(
                "/api/sec-analysis/search",
                headers={"X-SEC-Modeling-Key": "private-test"},
                json={"query": "q", "filingIds": []},
            ).status_code
            == 422
        )


def test_schema_rejects_unknown_model():
    with pytest.raises(ValueError):
        ModelingRequest.model_validate(
            {
                "runId": "r",
                "executionToken": "t",
                "cik": "0000320193",
                "accessionNo": "0000320193-26-000026",
                "extractionModel": "fake",
            }
        )


def test_stale_generations_do_not_search():
    class Store:
        def active(self, filing, stage):
            return (
                {"id": "new"}
                if stage == 1
                else {"id": "oldlexical", "inputGenerationId": "old"}
            )

        def query(self, *args, **kwargs):
            raise AssertionError("stale graph queried")

    assert search(SearchRequest(query="q", filingIds=["a"]), Store()) == {
        "items": [],
        "total": 0,
    }


@pytest.mark.parametrize(
    ("model2", "chunks", "generation", "expected_statements", "expected_exact"),
    [
        (None, 512, "model1", False, True),
        (None, 513, "model1", False, False),
        ({"id": "model2", "inputGenerationId": "old"}, 2, "model1", False, True),
        ({"id": "model2", "inputGenerationId": "model1"}, 2, "model2", True, False),
    ],
)
def test_search_uses_current_model1_chunks_until_model2_is_current(
    monkeypatch, model2, chunks, generation, expected_statements, expected_exact
):
    monkeypatch.setattr("domains.sec_modeling.search.embed_queries", lambda _: [[1.0]])

    class Store:
        def active(self, filing, stage):
            assert filing == "requested"
            return {"id": "model1", "searchableChunks": chunks} if stage == 1 else model2

    def candidates(request, store, generations, vector, *, include_statements, exact_first):
        assert generations == [generation]
        assert include_statements is expected_statements
        assert exact_first is expected_exact
        return [
            {
                "score": 1.0,
                "node": {
                    "id": "evidence",
                    "generationId": generation,
                    "filingId": "requested",
                    "kind": "statement" if include_statements else "chunk",
                    "text": "Supplier concentration",
                    "metadata": '{"itemId":"original-item","itemCode":"1A"}',
                },
            }
        ]

    monkeypatch.setattr("domains.sec_modeling.search.scoped_candidates", candidates)
    monkeypatch.setattr(
        "domains.sec_modeling.search.keyword_candidates", lambda *args, **kwargs: []
    )
    result = search(
        SearchRequest(query="supplier", filingIds=["requested"], itemCodes=["1A"]),
        Store(),
    )
    assert result["retrievalMode"] == "vector"
    assert [hit["generationId"] for hit in result["items"]] == [generation]
    assert [hit["itemId"] for hit in result["items"]] == ["original-item"]


def test_evidence_requires_published_generation():
    class Store:
        def query(self, cypher, **kwargs):
            assert "SecGeneration" in cypher
            return []

    assert evidence("draft", Store()) is None


def test_search_selects_one_generation_per_filing_in_mixed_scope(monkeypatch):
    monkeypatch.setattr("domains.sec_modeling.search.embed_queries", lambda _: [[1.0]])

    class Store:
        def active(self, filing, stage):
            publications = {
                ("first", 1): {"id": "first-1", "searchableChunks": 2},
                ("first", 2): {"id": "first-2", "inputGenerationId": "superseded"},
                ("second", 1): {"id": "second-1", "searchableChunks": 3},
                ("second", 2): {"id": "second-2", "inputGenerationId": "second-1"},
                ("legacy", 1): {"id": "legacy-1"},
            }
            return publications.get((filing, stage))

    def candidates(request, store, generations, vector, *, include_statements, exact_first):
        assert generations == ["first-1", "second-2"]
        assert include_statements
        assert not exact_first
        return []

    monkeypatch.setattr("domains.sec_modeling.search.scoped_candidates", candidates)
    monkeypatch.setattr(
        "domains.sec_modeling.search.keyword_candidates", lambda *args, **kwargs: []
    )
    request = SearchRequest(query="supplier", filingIds=["first", "second", "legacy"])
    assert search(request, Store())["items"] == []


def test_missing_embedding_uses_keywords_in_current_requested_filings(monkeypatch):
    def unavailable(_):
        raise ValueError("Ollama unavailable")

    monkeypatch.setattr("domains.sec_modeling.search.embed_queries", unavailable)

    class Store:
        def active(self, filing, stage):
            return {"id": "g1"} if stage == 1 else {"id": "g2", "inputGenerationId": "g1"}

        def query(self, cypher, **params):
            assert params == {"gens": ["g2"], "filings": ["requested"], "terms": ["supplier", "risk"]}
            assert "n.generationId IN $gens AND n.filingId IN $filings" in cypher
            base = {"id": "chunk", "generationId": "g2", "kind": "chunk", "text": "Supplier risk",
                    "metadata": '{"itemCode":"1A"}'}
            return [{"node": {**base, "filingId": filing}, "score": 1.0}
                    for filing in ("requested", "unrelated")]

    request = SearchRequest(query="supplier and risk", filingIds=["requested"], itemCodes=["1A"])
    result = search(request, Store())
    assert result["retrievalMode"] == "keyword"
    assert [(hit["filingId"], hit["keywordScore"]) for hit in result["items"]] == [("requested", 1.0)]
    assert search(request.model_copy(update={"itemCodes": ["7"]}), Store())["items"] == []
    assert search(request.model_copy(update={"query": "and the"}), Store())["items"] == []


def test_scoped_retrieval_uses_only_selected_compatible_generations(monkeypatch):
    monkeypatch.setattr("domains.sec_modeling.search.embed_queries", lambda text: [[1.0]])

    class Store:
        def active(self, filing, stage):
            assert filing == "requested"
            return (
                {"id": "first"}
                if stage == 1
                else {"id": "second", "inputGenerationId": "first"}
            )

        def query(self, cypher, **kwargs):
            assert kwargs["gens"] == ["second"]
            if "terms" in kwargs:
                assert "n.gemmaInputVersion=$version" in cypher
                return []
            return [
                {
                    "score": 1.0,
                    "node": {
                        "id": "v",
                        "kind": "chunk",
                        "text": "evidence",
                        "filingId": "requested",
                        "generationId": "second",
                        "metadata": json.dumps(
                            {"source": {"metadata": {"itemId": "i", "itemCode": "1"}}}
                        ),
                    },
                }
            ]

    result = search(SearchRequest(query="q", filingIds=["requested"]), Store())
    assert result["items"][0]["itemId"] == "i"


def test_extraction_model_never_serializes_credentials():
    from domains.sec_modeling.llm import OAuthExtractionLLM

    model = OAuthExtractionLLM(
        model="gpt-5.6-sol",
        api_key="arbitrary-private-test-value",
        api_base="http://127.0.0.1:2890/v1",
        is_chat_model=True,
    )
    assert "arbitrary-private-test-value" not in model.to_json()
    assert "temperature" not in model._get_model_kwargs()
    assert model._get_model_kwargs()["reasoning_effort"] == "low"
    assert "sec-extraction/2" in model.to_json()


@pytest.mark.parametrize("compact", [False, True])
def test_vector_cache_reuses_same_model_and_text(monkeypatch, compact):
    from llama_index.core.schema import TextNode

    from domains.sec_modeling.vector import Neo4jVectorIndex

    if compact:
        monkeypatch.setenv("SEC_MODELING_COMPACT_VECTOR_WRITES", "1")
    else:
        monkeypatch.delenv("SEC_MODELING_COMPACT_VECTOR_WRITES", raising=False)
    calls = []
    monkeypatch.setattr(
        "domains.sec_modeling.vector.embed",
        lambda texts: calls.append(texts) or [[0.5] * 768 for _ in texts],
    )

    class Store:
        def __init__(self):
            self.rows = []

        def query(self, cypher, **kwargs):
            if "RETURN key, vector" in cypher:
                return [
                    {"key": r["gemmaCacheKey"], "vector": r["gemmaEmbedding"]}
                    for r in self.rows
                    if r["gemmaCacheKey"] in kwargs["keys"]
                ]
            if compact:
                assert "CALL db.create.setNodeVectorProperty(n, 'gemmaEmbedding', row.vector)" in cypher
                for row in kwargs["rows"]:
                    assert "gemmaEmbedding" not in row["properties"]
                    self.rows.append({**row["properties"], "gemmaEmbedding": row["vector"]})
            else:
                assert "SET n += row" in cypher
                self.rows.extend(kwargs["rows"])
            return []

    store = Store()
    first = Neo4jVectorIndex(index_name="chunk", generation_id="first", filing_id="f")
    first._store = store
    second = Neo4jVectorIndex(index_name="chunk", generation_id="second", filing_id="f")
    second._store = store
    node = TextNode(text="Reported revenue evidence", id_="n")
    first.add_embeddings([node])
    second.add_embeddings([node])
    assert len(calls) == 1
    assert {r["generationId"] for r in store.rows} == {"first", "second"}
    assert all(r["gemmaDimensions"] == 768 for r in store.rows)


def test_vector_cache_rechecks_only_invalid_first_hits(monkeypatch):
    from domains.sec_modeling import vector

    zero = [0.0] * 768
    valid = [0.5] * 768
    recovered = [0.3] * 768
    embedded = [0.1] * 768
    looked_up = []
    sent_to_model = []

    class Store:
        def query(self, cypher, *, keys, model, version, dimensions):
            assert (model, version, dimensions) == (
                vector.MODEL, vector.INPUT_VERSION, vector.DIMENSIONS
            )
            looked_up.append(keys)
            if "LIMIT 1" in cypher:
                return [
                    {"key": "hit", "vector": valid},
                    {"key": "recoverable", "vector": zero},
                    {"key": "damaged", "vector": zero},
                ]
            return [
                {"key": "recoverable", "vector": zero},
                {"key": "recoverable", "vector": recovered},
                {"key": "damaged", "vector": zero},
            ]

    def embed(texts):
        sent_to_model.extend(texts)
        return [embedded for _ in texts]

    monkeypatch.setattr(vector, "embed", embed)
    request = {key: f"text for {key}" for key in ("hit", "recoverable", "damaged", "miss")}

    assert vector.document_vectors(Store(), request) == {
        "hit": valid, "recoverable": recovered, "damaged": embedded, "miss": embedded,
    }
    assert looked_up == [list(request), ["recoverable", "damaged"]]
    assert sent_to_model == ["text for damaged", "text for miss"]


@pytest.mark.parametrize(
    "dimension,similarity,state",
    [
        (1024, "COSINE", "ONLINE"),
        (768, "EUCLIDEAN", "ONLINE"),
        (768, "COSINE", "POPULATING"),
    ],
)
def test_wrong_vector_schema_rejected(dimension, similarity, state):
    from domains.sec_modeling.store import GraphStore

    store = object.__new__(GraphStore)
    store.query = lambda *args, **kwargs: [
        {
            "name": "sec_evidence_embedding_gemma",
            "type": "VECTOR",
            "state": state,
            "options": {
                "indexConfig": {
                    "vector.dimensions": dimension,
                    "vector.similarity_function": similarity,
                }
            },
        },
        {"name": "sec_embedding_cache_gemma", "state": "ONLINE"},
    ]
    with pytest.raises(ValueError, match="schema migration"):
        store.validate_indexes()


@pytest.mark.parametrize(
    "profile, ready, ddl_allowed",
    [("local", True, False), ("local", False, True), ("stage", False, False)],
)
def test_modeling_schema_bootstraps_only_when_local_schema_is_missing(
    profile, ready, ddl_allowed
):
    from domains.sec_modeling.store import GraphStore, ModelingSchemaNotReady

    store = object.__new__(GraphStore)
    store.profile = profile
    queries = []
    constraint_names = (
        "secgeneration_id", "secrecord_id", "secpublication_id", "secrun_id", "secvector_id"
    )

    def query(cypher, **params):
        nonlocal ready
        queries.append(cypher)
        if cypher.startswith("SHOW CONSTRAINTS"):
            return [{"name": name} for name in constraint_names] if ready else []
        if cypher.startswith("SHOW INDEXES"):
            return [
                {"name": name, "state": "ONLINE", "type": "VECTOR",
                 "options": {"indexConfig": {
                     "vector.dimensions": 768, "vector.similarity_function": "cosine",
                 }}}
                for name in params["names"]
            ]
        if cypher.startswith("CALL db.awaitIndex"):
            ready = True
        return []

    store.query = query
    if profile == "stage" and not ready:
        with pytest.raises(ModelingSchemaNotReady, match="schema migration"):
            store.initialize()
    else:
        store.initialize()

    if ddl_allowed:
        assert sum(cypher.startswith("CREATE") for cypher in queries) == 9
        assert sum(cypher.startswith("CALL db.awaitIndex") for cypher in queries) == 4
    else:
        assert all(cypher.startswith("SHOW") for cypher in queries)
        assert len(queries) == (2 if ready else 1)


def test_extraction_credentials_never_inherit_embedding_key(monkeypatch):
    from domains.sec_modeling.llm import extraction_api_key

    monkeypatch.setenv('OPENAI_API_KEY', 'private-embedding-credential')
    monkeypatch.delenv('SEC_EXTRACTION_API_KEY', raising=False)
    assert extraction_api_key() == 'oauth'
    monkeypatch.setenv('SEC_EXTRACTION_API_KEY', 'dedicated-extraction-credential')
    assert extraction_api_key() == 'dedicated-extraction-credential'
