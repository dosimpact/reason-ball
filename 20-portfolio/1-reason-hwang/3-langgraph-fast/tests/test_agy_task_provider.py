import httpx
import pytest

from infrastructure.llm.agy_task import agy_tasks_enabled, delegate_agy_task


@pytest.mark.asyncio
async def test_default_cannot_start_an_agy_task(monkeypatch):
    monkeypatch.delenv("AGENT_TASK_PROVIDER", raising=False)
    assert not agy_tasks_enabled()
    with pytest.raises(RuntimeError, match="AGENT_TASK_PROVIDER"):
        await delegate_agy_task("Summarize a memo")


def test_unknown_provider_fails_clearly(monkeypatch):
    monkeypatch.setenv("AGENT_TASK_PROVIDER", "unknown")
    with pytest.raises(ValueError, match="AGENT_TASK_PROVIDER"):
        agy_tasks_enabled()


@pytest.mark.asyncio
@pytest.mark.parametrize("status,payload,exception,message", [
    (429, {"error": "busy"}, RuntimeError, "429, busy"),
    (503, {"error": "login_required"}, RuntimeError, "503, login_required"),
    (200, {"response": "wrong envelope"}, TypeError, "result string"),
])
async def test_proxy_errors_reach_caller(monkeypatch, status, payload, exception, message):
    monkeypatch.setenv("AGENT_TASK_PROVIDER", "agy-oauth-proxy")

    async def respond(self, url, *, json):
        return httpx.Response(status, json=payload, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx.AsyncClient, "post", respond)
    with pytest.raises(exception, match=message):
        await delegate_agy_task("Summarize a memo")
