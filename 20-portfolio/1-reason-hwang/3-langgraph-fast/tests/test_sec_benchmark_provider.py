import json
import sqlite3
from contextlib import closing

import httpx
import pytest

from domains.sec_modeling import benchmark_usage, classification
from domains.sec_modeling.model2_policy import runtime_policy_hash
from domains.sec_modeling.model3_selection import selection_policy_hash


@pytest.fixture
def benchmark_env(tmp_path, monkeypatch):
    monkeypatch.setenv("SEC_BENCHMARK_USAGE_DIR", str(tmp_path))
    monkeypatch.setenv("SEC_BENCHMARK_SCOPE", "filing:2:1")
    monkeypatch.setenv("SEC_CLASSIFICATION_PROVIDER", "oauth-responses")
    monkeypatch.setenv("SEC_CLASSIFICATION_MODEL", "gpt-6-luna")
    monkeypatch.setenv("SEC_EXTRACTION_BASE_URL", "http://127.0.0.1:2890/v1")
    monkeypatch.setenv("SEC_EMBEDDING_API_KEY", "sk-fake")
    monkeypatch.setenv("SEC_EMBEDDING_BASE_URL", "https://api.openai.com/v1")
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
                                                "scores": [0.8],
                                            },
                                            {
                                                "name": "category",
                                                "refused": False,
                                                "scores": [0.25, 0.75],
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

    with closing(sqlite3.connect(benchmark_env / "usage.sqlite3")) as db:
        scope, purpose, status, usage = db.execute(
            "SELECT scope, purpose, status, usage_json FROM provider_attempts"
        ).fetchone()
    assert (scope, purpose, status) == ("filing:2:1", "model3-selection", 200)
    assert json.loads(usage) == {"input_tokens": 123, "output_tokens": 45}


def test_embedding_budget_retains_uncertain_attempt_and_settles_success(
    benchmark_env, monkeypatch
):
    monkeypatch.setattr(benchmark_usage, "EMBEDDING_SOFT_TOKENS", 8)
    requests = []

    def provider(request):
        requests.append(request)
        if len(requests) == 1:
            raise httpx.ReadTimeout("simulated lost response")
        return httpx.Response(200, json={"usage": {"prompt_tokens": 1}})

    def embed(client, text):
        return client.post(
            benchmark_usage.EMBEDDING_URL,
            json={"model": "text-embedding-3-small", "input": [text]},
        )

    with benchmark_usage.metered_client(
        "embedding", transport=httpx.MockTransport(provider)
    ) as client:
        with pytest.raises(httpx.ReadTimeout):
            embed(client, "first")
        with pytest.raises(benchmark_usage.BenchmarkBudgetExceeded):
            embed(client, "retry")
        assert embed(client, "abc").is_success
        assert embed(client, "ab").is_success
    assert len(requests) == 3
    with closing(sqlite3.connect(benchmark_env / "usage.sqlite3")) as db:
        assert db.execute(
            "SELECT status,reserved_tokens FROM provider_attempts ORDER BY id"
        ).fetchall() == [(None, 5), (200, 1), (200, 1)]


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
