import asyncio
import os

from llama_index.core.embeddings import BaseEmbedding
from openai import OpenAI

from domains.sec_modeling.benchmark_usage import (
    benchmark_preflight,
    metered_client,
    usage_enabled,
)

MODEL = "text-embedding-3-small"
DIMENSIONS = 1536


def embedding_credentials():
    key = os.getenv("SEC_EMBEDDING_API_KEY") or os.getenv("OPENAI_API_KEY", "")
    if not key.startswith("sk-"):
        raise ValueError(
            "SEC_EMBEDDING_API_KEY requires an OpenAI embedding credential"
        )
    return key, os.getenv("SEC_EMBEDDING_BASE_URL", "https://api.openai.com/v1")


def embed(texts):
    vectors, _ = embed_with_usage(texts)
    return vectors


def embed_with_usage(texts):
    benchmark_preflight()
    key, base = embedding_credentials()
    kwargs = {}
    if usage_enabled():
        kwargs["http_client"] = metered_client(
            "embedding", timeout=90, follow_redirects=False, trust_env=False
        )
    with OpenAI(api_key=key, base_url=base, timeout=90, **kwargs) as client:
        results = client.embeddings.create(
            model=MODEL, input=texts, dimensions=DIMENSIONS
        )
    vectors = [row.embedding for row in sorted(results.data, key=lambda r: r.index)]
    if len(vectors) != len(texts) or any(len(v) != DIMENSIONS for v in vectors):
        raise ValueError("Embedding response dimension/count mismatch")
    input_tokens = getattr(getattr(results, "usage", None), "prompt_tokens", None)
    return vectors, input_tokens


class BenchmarkEmbedding(BaseEmbedding):
    """Send Toolkit embedding requests through the shared runtime ledger."""

    def _get_query_embedding(self, query):
        return embed([query])[0]

    async def _aget_query_embedding(self, query):
        return await asyncio.to_thread(self._get_query_embedding, query)

    def _get_text_embedding(self, text):
        return self._get_query_embedding(text)

    def _get_text_embeddings(self, texts):
        return embed(texts)
