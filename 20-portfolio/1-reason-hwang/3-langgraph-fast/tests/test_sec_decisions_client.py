import httpx
import pytest

from domains.sec_modeling import decisions_client


@pytest.fixture(autouse=True)
def direct_mode(monkeypatch):
    monkeypatch.delenv("SEC_BENCHMARK_USAGE_DIR", raising=False)
    monkeypatch.delenv("SEC_CLASSIFICATION_PROVIDER", raising=False)


def test_decisions_retries_transient_rate_limit(monkeypatch):
    responses = iter([
        httpx.Response(429, headers={"Retry-After": "3"}),
        httpx.Response(429, headers={"Retry-After": "invalid"}),
        httpx.Response(200, json={"answers": []}),
    ])
    delays = []
    monkeypatch.setattr(decisions_client.time, "sleep", delays.append)
    with httpx.Client(transport=httpx.MockTransport(lambda _: next(responses))) as client:
        assert decisions_client.request_decisions(client, {}) == {"answers": []}
    assert delays == [3, 15]


@pytest.mark.parametrize("response", [
    httpx.Response(429, json={"error": {"code": "insufficient_quota", "message": "private"}}),
    httpx.Response(429, headers={"Retry-After": "120"}),
    httpx.Response(503),
])
def test_decisions_fails_without_retry_when_cooldown_cannot_help(monkeypatch, response):
    delays = []
    monkeypatch.setattr(decisions_client.time, "sleep", delays.append)
    with (
        httpx.Client(transport=httpx.MockTransport(lambda _: response)) as client,
        pytest.raises(ValueError, match=f"^OpenAI Decisions API failed with HTTP {response.status_code}$"),
    ):
        decisions_client.request_decisions(client, {})
    assert delays == []


def test_decisions_stops_after_two_retries(monkeypatch):
    delays = []
    monkeypatch.setattr(decisions_client.time, "sleep", delays.append)
    with (
        httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(429))) as client,
        pytest.raises(ValueError, match="HTTP 429"),
    ):
        decisions_client.request_decisions(client, {})
    assert delays == [5, 15]
