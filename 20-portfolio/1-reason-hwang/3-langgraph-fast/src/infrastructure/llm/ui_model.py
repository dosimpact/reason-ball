from __future__ import annotations

import os
import re
from dataclasses import dataclass

from langchain_openai import ChatOpenAI
from pydantic import SecretStr

from infrastructure.llm.chat_model import ChatModelSettings
from infrastructure.llm.reasoning_summary import active_reasoning_summary_collector


class OAuthResponsesChatOpenAI(ChatOpenAI):
    """Codex accepts typed developer messages, but rejects typed system messages.

    Keep this compatibility rule local to the demo's OAuth provider. API-key
    requests and the existing Chat Completions provider retain their own format.
    """

    def _get_request_payload(self, input_, *, stop=None, **kwargs):
        payload = super()._get_request_payload(input_, stop=stop, **kwargs)
        payload["input"] = [
            {**item, "role": "developer"}
            if item.get("type") == "message" and item.get("role") == "system"
            else item
            for item in payload.get("input", [])
        ]
        return payload


@dataclass(frozen=True)
class ModelSettings:
    provider: str
    model: str
    base_url: str
    api_key: str

    @classmethod
    def from_env(cls) -> ModelSettings:
        settings = ChatModelSettings.from_env()
        return cls(settings.provider, settings.model, settings.base_url, settings.api_key)

    def build(self) -> ChatOpenAI:
        oauth_proxy = self.provider == "oauth-proxy"
        model_class = OAuthResponsesChatOpenAI if oauth_proxy else ChatOpenAI
        collector = active_reasoning_summary_collector()
        direct_reasoning_model = (
            re.match(r"^(?:gpt-[56](?:[.\-]|$)|o[134](?:-|$))", self.model)
            and not re.search(r"-(?:chat|audio|image|search|realtime|preview)(?:-|$)", self.model)
            and not self.model.startswith("o1-mini")
        )
        summary_enabled = collector is not None and bool(oauth_proxy or direct_reasoning_model)
        reasoning = {"summary": "auto"} if summary_enabled else None
        if reasoning is not None and oauth_proxy and re.match(r"^gpt-6(?:[.\-]|$)", self.model):
            reasoning["effort"] = "medium"
        callbacks = None
        if os.getenv("SEC_LEXICAL_PILOT_ONLY") == "1":
            from infrastructure.llm.pilot_usage import PilotUsage

            if not oauth_proxy:
                raise ValueError("SEC pilot requires the OAuth proxy")
            callbacks = [PilotUsage(os.environ["SEC_BENCHMARK_USAGE_DIR"],
                                    os.environ["SEC_LEXICAL_PILOT_MODE"], self.model)]
        model = model_class(
            callbacks=callbacks,
            model=self.model, base_url=self.base_url, api_key=SecretStr(self.api_key),
            use_responses_api=oauth_proxy or summary_enabled,
            streaming=True, disable_streaming=False, timeout=120, max_retries=1,
            reasoning=reasoning,
        )
        if summary_enabled and collector is not None:
            collector.observe(model.root_async_client)
        return model
