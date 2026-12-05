"""Provider-attempt telemetry and a shared, fail-closed embedding budget."""

import json
import os
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit

import httpx

# text-embedding-3-small's benchmark rate is USD 0.02 per million tokens.
# Store integer token equivalents. Reserve from UTF-8 bytes, an upper bound
# on the number of tokens when embedding the exact nonempty text strings.
EMBEDDING_USD_PER_MILLION = 0.02
EMBEDDING_HARD_TOKENS = 500_000_000
EMBEDDING_SOFT_TOKENS = 400_000_000
EMBEDDING_URL = "https://api.openai.com/v1/embeddings"


def usage_enabled():
    return bool(os.getenv("SEC_BENCHMARK_USAGE_DIR"))


def benchmark_preflight():
    if not usage_enabled():
        return
    if os.getenv("SEC_CLASSIFICATION_PROVIDER") != "oauth-responses":
        raise ValueError("Benchmark requires OAuth classification")
    oauth_base()
    if not os.getenv("SEC_EMBEDDING_API_KEY", "").startswith("sk-"):
        raise ValueError("Benchmark requires a dedicated embedding key")
    if (
        os.getenv("SEC_EMBEDDING_BASE_URL", "https://api.openai.com/v1").rstrip("/")
        != "https://api.openai.com/v1"
    ):
        raise ValueError("Benchmark requires the official embedding endpoint")


def oauth_base():
    base = os.getenv("SEC_EXTRACTION_BASE_URL", "")
    parsed = urlsplit(base)
    if (
        parsed.scheme not in {"http", "https"}
        or parsed.hostname not in {"localhost", "127.0.0.1", "::1"}
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
        or parsed.path.rstrip("/") != "/v1"
    ):
        raise ValueError(
            "SEC_EXTRACTION_BASE_URL must identify the local OAuth proxy /v1"
        )
    return base.rstrip("/")


def _database():
    directory = Path(os.environ["SEC_BENCHMARK_USAGE_DIR"])
    if not directory.is_absolute():
        raise ValueError("SEC_BENCHMARK_USAGE_DIR must be absolute")
    directory.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(directory / "usage.sqlite3", timeout=30)
    db.execute(
        """CREATE TABLE IF NOT EXISTS provider_attempts (
            id INTEGER PRIMARY KEY, created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            scope TEXT NOT NULL, purpose TEXT NOT NULL, model TEXT NOT NULL,
            reserved_tokens INTEGER NOT NULL DEFAULT 0, status INTEGER,
            usage_json TEXT, elapsed_ms INTEGER
        )"""
    )
    fields = db.execute("PRAGMA table_info(provider_attempts)").fetchall()
    if not any(field[1] == "elapsed_ms" for field in fields):
        with db:
            db.execute("BEGIN IMMEDIATE")
            fields = db.execute("PRAGMA table_info(provider_attempts)").fetchall()
            if not any(field[1] == "elapsed_ms" for field in fields):
                db.execute(
                    "ALTER TABLE provider_attempts ADD COLUMN elapsed_ms INTEGER"
                )
    return db


class BenchmarkBudgetExceeded(RuntimeError):
    pass


def _reserve(model, purpose, tokens):
    with closing(_database()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if tokens:
            committed = db.execute(
                "SELECT COALESCE(SUM(reserved_tokens), 0) FROM provider_attempts"
            ).fetchone()[0]
            projected = committed + tokens
            if projected > EMBEDDING_HARD_TOKENS or projected > EMBEDDING_SOFT_TOKENS:
                raise BenchmarkBudgetExceeded(
                    "SEC benchmark embedding budget exhausted"
                )
        return db.execute(
            """INSERT INTO provider_attempts (scope, purpose, model, reserved_tokens)
            VALUES (?, ?, ?, ?)""",
            (os.getenv("SEC_BENCHMARK_SCOPE", ""), purpose, model, tokens),
        ).lastrowid


def _record(attempt, status, usage, tokens, elapsed_ms):
    with closing(_database()) as db, db:
        db.execute(
            """UPDATE provider_attempts SET status=?, usage_json=?,
            reserved_tokens=COALESCE(?, reserved_tokens), elapsed_ms=? WHERE id=?""",
            (
                status,
                json.dumps(usage) if usage is not None else None,
                tokens,
                elapsed_ms,
                attempt,
            ),
        )


def extraction_purpose(body):
    for message in body.get("messages", []):
        content = message.get("content")
        texts = (
            [content]
            if isinstance(content, str)
            else [
                part.get("text", "") for part in content or [] if isinstance(part, dict)
            ]
        )
        for text in texts:
            if not isinstance(text, str):
                continue
            prefix, marker, marked = text[:512].partition("Policy: ")
            instruction = marked.partition("\n")[2] if marker else prefix
            if instruction.startswith("Extract SEC filing analysis statements."):
                return "statement-extraction"
            if instruction.startswith("Extract a compact SEC navigational graph."):
                return "entity-fact-extraction"
            if instruction.startswith(
                "Strict repair: output each input proposition EXACTLY ONCE"
            ) and instruction.partition("\n")[2].startswith(
                "Extract a compact SEC navigational graph."
            ):
                return "entity-fact-repair"
    return "extraction"


def metered_client(purpose, **kwargs):
    if not usage_enabled():
        return httpx.Client(**kwargs)
    embedding = purpose == "embedding"

    def before(request):
        expected = (
            EMBEDDING_URL
            if embedding
            else (
                oauth_base()
                + ("/chat/completions" if purpose == "extraction" else "/responses")
            )
        )
        if request.method != "POST" or str(request.url) != expected:
            raise ValueError("Unexpected SEC benchmark provider request")
        if not embedding and request.headers.get("Authorization", "").startswith(
            "Bearer sk-"
        ):
            raise ValueError("A public API key cannot be sent to the OAuth proxy")
        body = json.loads(request.content)
        tokens = 0
        if embedding:
            texts = body.get("input")
            if (
                body.get("model") != "text-embedding-3-small"
                or not isinstance(texts, list)
                or not texts
                or any(not isinstance(text, str) or not text for text in texts)
            ):
                raise ValueError("Benchmark embedding requires nonempty text inputs")
            tokens = sum(len(text.encode("utf-8")) for text in texts)
        usage_purpose = extraction_purpose(body) if purpose == "extraction" else purpose
        request.extensions["sec_usage_attempt"] = _reserve(
            body["model"], usage_purpose, tokens
        )
        request.extensions["sec_usage_reserved"] = tokens
        request.extensions["sec_usage_started"] = time.monotonic_ns()

    def after(response):
        response.read()
        usage = None
        if response.is_success:
            try:
                usage = response.json().get("usage")
            except (ValueError, AttributeError):
                pass
        charged = None
        if embedding and isinstance(usage, dict):
            tokens = usage.get("prompt_tokens")
            if type(tokens) is int and tokens >= 0:
                charged = tokens
        request = response.request
        elapsed_ms = (
            time.monotonic_ns() - request.extensions["sec_usage_started"]
        ) // 1_000_000
        _record(
            request.extensions["sec_usage_attempt"],
            response.status_code,
            usage,
            charged,
            elapsed_ms,
        )
        if charged is not None and charged > request.extensions["sec_usage_reserved"]:
            raise ValueError(
                "Embedding provider usage exceeded the benchmark reservation"
            )

    return httpx.Client(
        event_hooks={"request": [before], "response": [after]}, **kwargs
    )
