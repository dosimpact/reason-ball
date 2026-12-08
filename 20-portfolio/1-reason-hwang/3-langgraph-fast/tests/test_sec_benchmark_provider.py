import json
import sqlite3
from contextlib import closing

import httpx
import pytest

from domains.sec_modeling import benchmark_usage, classification, embedding
from domains.sec_modeling.model2_policy import runtime_policy_hash
from domains.sec_modeling.model3_selection import selection_policy_hash


@pytest.fixture
def benchmark_env(tmp_path, monkeypatch):
    monkeypatch.setenv("SEC_BENCHMARK_USAGE_DIR", str(tmp_path))
    monkeypatch.setenv("SEC_BENCHMARK_SCOPE", "filing:2:1")
    monkeypatch.setenv("SEC_CLASSIFICATION_PROVIDER", "oauth-responses")
    monkeypatch.setenv("SEC_CLASSIFICATION_MODEL", "gpt-6-luna")
    monkeypatch.setenv("SEC_EXTRACTION_BASE_URL", "http://127.0.0.1:2890/v1")
    return tmp_path


def test_structured_scores_and_usage(benchmark_env):
    def provider(request):
        assert str(request.url) == "http://127.0.0.1:2890/v1/responses"
        body = json.loads(request.content)
        assert body["text"]["format"]["strict"]
        assert body["model"] == "gpt-6-luna"
        return httpx.Response(
            200,
            json={
                "model": "gpt-6-luna",
                "status": "completed",
                "output": [
                    {
                        "type": "message",
                        "content": [
                            {
                                "type": "output_text",
                                "text": json.dumps(
                                    {
                                        "rows": [
                                            {
                                                "name": "importance",
                                                "refused": False,
                                                "scores": [80],
                                            },
                                            {
                                                "name": "category",
                                                "refused": False,
                                                "scores": [20, 60],
                                            },
                                        ]
                                    }
                                ),
                            }
                        ],
                    }
                ],
                "usage": {"input_tokens": 123, "output_tokens": 45},
            },
        )

    questions = [
        {"name": "importance", "type": "predicate"},
        {
            "name": "category",
            "type": "choice",
            "choices": [{"value": "A"}, {"value": "B"}],
        },
    ]
    body = {"input": "evidence", "questions": questions}
    with benchmark_usage.metered_client(
        "model3-selection", transport=httpx.MockTransport(provider)
    ) as client:
        response = classification.request_scores(client, body)
    assert response["answers"][0]["probability"] == 0.8
    assert response["answers"][1]["choice"] == "B"
    assert response["answers"][1]["confidence"] == 0.75

    with closing(sqlite3.connect(benchmark_env / "usage.sqlite3")) as db:
        scope, purpose, status, usage = db.execute(
            "SELECT scope, purpose, status, usage_json FROM provider_attempts"
        ).fetchone()
    assert (scope, purpose, status) == ("filing:2:1", "model3-selection", 200)
    assert json.loads(usage) == {"input_tokens": 123, "output_tokens": 45}


def test_local_embedding_telemetry_and_prefixes(benchmark_env, monkeypatch):
    requests = []
    vector = [0.1] * embedding.DIMENSIONS

    def provider(request):
        assert str(request.url) == "http://127.0.0.1:11434/api/embed"
        assert "Authorization" not in request.headers
        body = json.loads(request.content)
        assert body["model"] == embedding.MODEL
        assert body["truncate"] is False
        requests.extend(body["input"])
        return httpx.Response(200, json={
            "embeddings": [vector for _ in body["input"]], "prompt_eval_count": 6,
        })

    metered = benchmark_usage.metered_client
    monkeypatch.setattr(
        benchmark_usage, "metered_client",
        lambda purpose, **kwargs: metered(purpose, transport=httpx.MockTransport(provider), **kwargs),
    )
    assert embedding.embed(["filing text"]) == [vector]
    assert embedding.embed_with_usage(["supply risk"], query=True) == ([vector], 6)
    assert requests == ["title: none | text: filing text", "task: search result | query: supply risk"]
    with closing(sqlite3.connect(benchmark_env / "usage.sqlite3")) as db:
        rows = db.execute("SELECT status,reserved_tokens,usage_json FROM provider_attempts").fetchall()
    assert rows == [(200, 0, '{"prompt_tokens": 6}')] * 2


def test_local_embedding_rejects_external_provider(monkeypatch):
    monkeypatch.setenv("SEC_OLLAMA_BASE_URL", "https://api.openai.com/v1")
    with pytest.raises(ValueError, match="local Ollama"):
        embedding.embed(["filing text"])


@pytest.mark.parametrize(
    ("option", "document_batches"),
    [("32", [32, 32, 32, 32, 2]), ("64", [64, 64, 2]), ("128", [128, 2])],
)
def test_local_document_batch_option_preserves_order_and_query_batch_size(
    monkeypatch, option, document_batches
):
    batches = []
    document_count = 130
    documents = [str(index) for index in range(1, document_count + 1)]

    def provider(request):
        texts = json.loads(request.content)["input"]
        batches.append(len(texts))
        return httpx.Response(200, json={
            "embeddings": [[float(text.rsplit(" ", 1)[1])] * embedding.DIMENSIONS for text in texts],
            "prompt_eval_count": len(texts),
        })

    monkeypatch.setattr(
        benchmark_usage, "metered_client",
        lambda _purpose, **kwargs: httpx.Client(transport=httpx.MockTransport(provider), **kwargs),
    )
    monkeypatch.setenv("SEC_OLLAMA_DOCUMENT_BATCH_SIZE", option)
    for query, expected_batches in ((False, document_batches), (True, [16] * 8 + [2])):
        batches.clear()
        vectors, tokens = embedding.embed_with_usage(documents, query=query)
        assert batches == expected_batches
        assert [row[0] for row in vectors] == list(range(1, document_count + 1))
        assert tokens == document_count

    monkeypatch.setenv("SEC_OLLAMA_DOCUMENT_BATCH_SIZE", "256")
    with pytest.raises(ValueError, match="must be 16, 32, 64, or 128"):
        embedding.embed(documents)


def test_oauth_policy_isolated_and_public_extraction_rejected(
    benchmark_env, monkeypatch
):
    oauth_hashes = runtime_policy_hash(), selection_policy_hash()
    monkeypatch.setenv("SEC_CLASSIFICATION_PROVIDER", "openai-decisions")
    assert all(
        oauth != direct
        for oauth, direct in zip(
            oauth_hashes, (runtime_policy_hash(), selection_policy_hash())
        )
    )
    with pytest.raises(ValueError, match="requires OAuth classification"):
        benchmark_usage.benchmark_preflight()
    monkeypatch.setenv("SEC_CLASSIFICATION_PROVIDER", "oauth-responses")
    monkeypatch.setenv("SEC_EXTRACTION_BASE_URL", "https://api.openai.com/v1")
    with pytest.raises(ValueError, match="local OAuth proxy"):
        benchmark_usage.benchmark_preflight()


def test_malformed_ordinal_batch_splits_without_dropping_questions(monkeypatch):
    seen = []
    questions = [{"name": str(number), "type": "predicate"} for number in range(4)]

    def structured(_, __, ___, ____, payload):
        names = [row["name"] for row in payload["questions"]]
        seen.append(names)
        if len(names) == 4:
            return {"rows": []}, {"input_tokens": 8}
        return {
            "rows": [{"name": name, "refused": False, "scores": [50]} for name in names]
        }, {"input_tokens": 4}

    monkeypatch.setattr(classification, "_request_structured", structured)
    reply = classification.request_scores(
        None, {"input": "evidence", "questions": questions}
    )
    assert seen == [["0", "1", "2", "3"], ["0", "1"], ["2", "3"]]
    assert [answer["name"] for answer in reply["answers"]] == ["0", "1", "2", "3"]
    assert all(answer["probability"] == 0.5 for answer in reply["answers"])


def test_malformed_singleton_is_rejected_without_fabricating_a_score(monkeypatch):
    def structured(*_):
        return {"rows": [{"name": "one", "refused": False, "scores": [101]}]}, {}

    monkeypatch.setattr(classification, "_request_structured", structured)
    with pytest.raises(classification.MalformedScores, match="Invalid ordinal"):
        classification.request_scores(
            None,
            {"input": "evidence", "questions": [{"name": "one", "type": "predicate"}]},
        )


def test_metered_extraction_labels_only_fixed_prompt_prefixes(benchmark_env):
    from domains.sec_modeling.model2_policy import PROPOSITIONS_PROMPT, TOPICS_PROMPT

    def provider(_):
        return httpx.Response(200, json={"usage": {"prompt_tokens": 20}})

    with benchmark_usage.metered_client(
        "extraction", transport=httpx.MockTransport(provider)
    ) as client:
        for content in (
            f"Policy: fixture\n{PROPOSITIONS_PROMPT}",
            [{"type": "text", "text": f"Policy: fixture\n{TOPICS_PROMPT}"}],
            "Strict repair: output each input proposition EXACTLY ONCE.\n" + TOPICS_PROMPT,
            "Unrecognized prompt.",
        ):
            assert client.post(
                "http://127.0.0.1:2890/v1/chat/completions",
                json={"model": "gpt-5.6-sol", "messages": [{"content": content}]},
            ).is_success
    with closing(sqlite3.connect(benchmark_env / "usage.sqlite3")) as db:
        assert db.execute(
            "SELECT purpose FROM provider_attempts ORDER BY id"
        ).fetchall() == [
            ("statement-extraction",),
            ("entity-fact-extraction",),
            ("entity-fact-repair",),
            ("extraction",),
        ]


def test_model2_milestone_keeps_missing_spans_and_unions_overlaps(tmp_path):
    from scripts.benchmark_sec_model2_phases import PhaseSpans, phase_timings

    spans = PhaseSpans(tmp_path / "phases.jsonl")
    spans.append(("topicScoring", 0, 1_000_000_000))
    spans.append(("topicScoring", 500_000_000, 2_000_000_000))
    spans.append(("topicScoring", 3_000_000_000, 4_000_000_000))
    result = phase_timings(spans)
    assert result["topicScoring"] == {"elapsedSeconds": 3.0, "observedSpans": 3}
    assert result["statements"] == {"elapsedSeconds": None, "observedSpans": 0}
    assert len(spans.path.read_text().splitlines()) == 3
