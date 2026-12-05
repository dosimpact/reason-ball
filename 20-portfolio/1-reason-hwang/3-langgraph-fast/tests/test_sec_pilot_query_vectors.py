"""Check isolated and concurrent Canvas query accounting without provider spend."""

from concurrent.futures import ThreadPoolExecutor
from time import sleep

import pytest

from domains.sec_modeling import pilot_query_vectors as live


@pytest.fixture
def usage_env(tmp_path, monkeypatch):
    monkeypatch.setenv("SEC_BENCHMARK_USAGE_DIR", str(tmp_path))
    monkeypatch.setenv("SEC_CLASSIFICATION_PROVIDER", "oauth-responses")
    monkeypatch.setenv("SEC_EXTRACTION_BASE_URL", "http://127.0.0.1:2890/v1")
    monkeypatch.setenv("SEC_EMBEDDING_API_KEY", "sk-fake")
    monkeypatch.setenv("SEC_EMBEDDING_BASE_URL", "https://api.openai.com/v1")
    return tmp_path


def test_offline_vector_does_not_seed_guarded_live_cache(usage_env, monkeypatch):
    vector = [0.5] * live.DIMENSIONS
    live_vector = [0.3] * live.DIMENSIONS
    monkeypatch.setattr(live, "embed_with_usage", lambda texts: ([live_vector], 3))
    offline, trace = live.resolve_live_query_vector("test query", precomputed=vector)
    assert offline == vector
    assert trace["source"] == "offline-precomputed"
    assert not list(usage_env.iterdir())

    result, fresh = live.resolve_live_query_vector("test query")
    result_repeat, repeated = live.resolve_live_query_vector("test query")
    assert result == result_repeat == live_vector
    assert fresh["requestInputTokens"] == 3
    assert fresh["estimatedDirectUsd"] > 0
    assert fresh["queryHash"] == repeated["queryHash"]
    assert repeated["cacheHit"] is True
    assert repeated["requestInputTokens"] == repeated["estimatedDirectUsd"] == 0


def test_concurrent_live_caches_share_one_paid_lookup(usage_env, monkeypatch):
    calls = []
    vector = [0.7] * live.DIMENSIONS

    def embed(texts):
        calls.append(texts)
        sleep(0.03)
        return [vector], 7

    monkeypatch.setattr(live, "embed_with_usage", embed)
    with ThreadPoolExecutor(max_workers=2) as pool:
        traces = [
            trace
            for _, trace in pool.map(live.resolve_live_query_vector, ["shared"] * 2)
        ]
    assert calls == [["shared"]]
    assert sum(trace["requestInputTokens"] for trace in traces) == 7
    assert sum(trace["cacheHit"] for trace in traces) == 1


def test_guard_rejects_live_attempt_before_provider_when_misconfigured(
    usage_env, monkeypatch
):
    monkeypatch.setenv("SEC_CLASSIFICATION_PROVIDER", "openai-decisions")
    with pytest.raises(ValueError, match="requires OAuth classification"):
        live.resolve_live_query_vector("requires guard")
    assert not list(usage_env.iterdir())
