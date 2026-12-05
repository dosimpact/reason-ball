"""Shared live SEC query embeddings. Offline vectors never populate this cache."""

import json
import os
import sqlite3
from contextlib import closing
from hashlib import sha256
from pathlib import Path

from domains.sec_modeling.benchmark_usage import (
    EMBEDDING_USD_PER_MILLION,
    benchmark_preflight,
    usage_enabled,
)
from domains.sec_modeling.embedding import DIMENSIONS, MODEL, embed_with_usage


def _trace(query_hash, source, input_tokens, query):
    upper_tokens = len(query.encode("utf-8")) if input_tokens is None else input_tokens
    return {
        "model": MODEL,
        "queryHash": query_hash,
        "source": source,
        "cacheHit": source == "live-cache",
        "requestInputTokens": input_tokens,
        "estimatedDirectUsd": upper_tokens * EMBEDDING_USD_PER_MILLION / 1_000_000,
        "costUsesTokenUpperBound": input_tokens is None,
    }


def resolve_live_query_vector(query, *, precomputed=None):
    """Use one guarded live provider request per exact query and model."""
    if not query.strip():
        raise ValueError("SEC pilot query must contain text")
    query_hash = sha256(query.encode("utf-8")).hexdigest()
    if precomputed is not None:
        return precomputed, _trace(query_hash, "offline-precomputed", 0, query)
    benchmark_preflight()
    if not usage_enabled():
        vectors, input_tokens = embed_with_usage([query])
        return vectors[0], _trace(
            query_hash, "provider-cache-disabled", input_tokens, query
        )

    directory = Path(os.environ["SEC_BENCHMARK_USAGE_DIR"])
    if not directory.is_absolute():
        raise ValueError("SEC_BENCHMARK_USAGE_DIR must be absolute")
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "live-pilot-query-vectors.sqlite3"
    with closing(sqlite3.connect(path, timeout=120)) as db, db:
        db.execute(
            """CREATE TABLE IF NOT EXISTS query_vectors (
                model TEXT NOT NULL, dimensions INTEGER NOT NULL,
                hash TEXT NOT NULL, vector TEXT NOT NULL,
                PRIMARY KEY (model, dimensions, hash)
            )"""
        )
        # Separate from the provider cost database. This serializes live misses
        # even when Canvas modes run in different processes.
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT vector FROM query_vectors WHERE model=? AND dimensions=? AND hash=?",
            (MODEL, DIMENSIONS, query_hash),
        ).fetchone()
        if row is not None:
            vector = json.loads(row[0])
            if not isinstance(vector, list) or len(vector) != DIMENSIONS:
                raise ValueError("Cached SEC query embedding dimensions do not match")
            return vector, _trace(query_hash, "live-cache", 0, query)
        vectors, input_tokens = embed_with_usage([query])
        vector = vectors[0]
        db.execute(
            "INSERT INTO query_vectors (model, dimensions, hash, vector) VALUES (?, ?, ?, ?)",
            (MODEL, DIMENSIONS, query_hash, json.dumps(vector)),
        )
        return vector, _trace(query_hash, "live-provider", input_tokens, query)
