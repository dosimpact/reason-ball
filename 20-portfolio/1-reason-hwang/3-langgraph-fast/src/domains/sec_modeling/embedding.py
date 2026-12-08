"""Local EmbeddingGemma retrieval embeddings shared by SEC ingestion and search."""

import asyncio
import os
from hashlib import sha256
from math import isfinite
from urllib.parse import urlsplit

from llama_index.core.embeddings import BaseEmbedding

MODEL = "embeddinggemma-2:270m-nvfp4-text"
DIMENSIONS = 768
INPUT_VERSION = "gemma-retrieval/1"
VECTOR_INDEX = "sec_evidence_embedding_gemma"
CACHE_INDEX = "sec_embedding_cache_gemma"
DOCUMENT_PREFIX = "title: none | text: "
QUERY_PREFIX = "task: search result | query: "
BATCH_SIZE = 16


def embedding_url():
    base = os.getenv("SEC_OLLAMA_BASE_URL", "http://127.0.0.1:11434")
    parsed = urlsplit(base)
    if (
        parsed.scheme not in {"http", "https"}
        or parsed.hostname
        not in {"127.0.0.1", "localhost", "::1", "ollama", "host.docker.internal"}
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path not in {"", "/"}
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("SEC_OLLAMA_BASE_URL must identify a local Ollama service")
    return base.rstrip("/") + "/api/embed"


def embedding_cache_key(text, *, query=False):
    prefix = QUERY_PREFIX if query else DOCUMENT_PREFIX
    return sha256(
        f"{MODEL}:{DIMENSIONS}:{INPUT_VERSION}:{prefix}{text}".encode()
    ).hexdigest()


def valid_vector(vector):
    return (
        isinstance(vector, list)
        and len(vector) == DIMENSIONS
        and all(type(value) in (int, float) and isfinite(value) for value in vector)
        and any(vector)
    )


def embed(texts):
    return embed_with_usage(texts)[0]


def embed_queries(texts):
    return embed_with_usage(texts, query=True)[0]


def document_batch_size():
    configured = os.getenv("SEC_OLLAMA_DOCUMENT_BATCH_SIZE", str(BATCH_SIZE))
    if configured not in ("16", "32", "64", "128"):
        raise ValueError("SEC_OLLAMA_DOCUMENT_BATCH_SIZE must be 16, 32, 64, or 128")
    return int(configured)


def embed_with_usage(texts, *, query=False):
    if not texts:
        return [], 0
    if any(not isinstance(text, str) or not text.strip() for text in texts):
        raise ValueError("SEC embedding inputs must contain text")
    from domains.sec_modeling.benchmark_usage import metered_client

    prefix = QUERY_PREFIX if query else DOCUMENT_PREFIX
    batch_size = BATCH_SIZE if query else document_batch_size()
    vectors = []
    input_tokens = 0
    with metered_client(
        "embedding", timeout=90, follow_redirects=False, trust_env=False
    ) as client:
        for offset in range(0, len(texts), batch_size):
            batch = texts[offset : offset + batch_size]
            response = client.post(
                embedding_url(),
                json={
                    "model": MODEL,
                    "input": [prefix + text for text in batch],
                    "truncate": False,
                },
            )
            response.raise_for_status()
            result = response.json()
            values = result.get("embeddings")
            if (
                not isinstance(values, list)
                or len(values) != len(batch)
                or not all(map(valid_vector, values))
            ):
                raise ValueError(
                    "SEC embedding response has invalid vectors or dimensions"
                )
            vectors.extend(values)
            tokens = result.get("prompt_eval_count")
            input_tokens = (
                input_tokens + tokens
                if input_tokens is not None and type(tokens) is int
                else None
            )
    return vectors, input_tokens


class SecEmbedding(BaseEmbedding):
    """Adapt the shared local embedding provider to the GraphRAG Toolkit."""

    def _get_query_embedding(self, query):
        return embed_queries([query])[0]

    async def _aget_query_embedding(self, query):
        return await asyncio.to_thread(self._get_query_embedding, query)

    def _get_text_embedding(self, text):
        return embed([text])[0]

    def _get_text_embeddings(self, texts):
        return embed(texts)
