"""Delegate an independent task to the signed-in Antigravity CLI."""
import os

import httpx


def agy_tasks_enabled() -> bool:
    provider = os.getenv("AGENT_TASK_PROVIDER", "").strip() or "disabled"
    if provider not in {"disabled", "agy-oauth-proxy"}:
        raise ValueError("AGENT_TASK_PROVIDER must be disabled or agy-oauth-proxy")
    return provider == "agy-oauth-proxy"


async def delegate_agy_task(task: str) -> str:
    if not agy_tasks_enabled():
        raise RuntimeError("Enable agy tasks with AGENT_TASK_PROVIDER=agy-oauth-proxy")
    if not isinstance(task, str) or not task.strip():
        raise ValueError("Provide a non-empty task")

    base_url = os.getenv("AGY_TASK_BASE_URL", "").strip() or "http://127.0.0.1:2891"
    # The CLI can take two minutes. Do not retry a task after it was submitted.
    async with httpx.AsyncClient(timeout=httpx.Timeout(135, connect=5), trust_env=False) as client:
        try:
            response = await client.post(f"{base_url.rstrip('/')}/v1/tasks", json={"task": task})
        except httpx.ConnectError as error:
            raise RuntimeError("Cannot connect to the agy proxy. Check AGY_TASK_BASE_URL and start the proxy.") from error
    if response.is_error:
        try:
            payload = response.json()
        except ValueError:
            payload = None
        code = payload.get("error") if isinstance(payload, dict) else None
        raise RuntimeError(f"agy task failed (HTTP {response.status_code}, {code or 'upstream_error'})")
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict) or not isinstance(payload.get("result"), str):
        raise TypeError("agy proxy response must contain a result string")
    return payload["result"]
