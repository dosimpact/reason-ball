"""Warm the existing Model 2 extraction cache for a pinned recent S&P 500 batch."""

import argparse
import fcntl
import hashlib
import json
import os
import re
import sys
from pathlib import Path
from time import sleep
from urllib.parse import urlsplit

import httpx
from graphrag_toolkit.lexical_graph.errors import ModelError

from domains.sec_modeling.chunking import MODEL2_CHUNKER_VERSION
from domains.sec_modeling.contracts import ModelingRequest
from domains.sec_modeling.model2 import warm_lexical_extraction
from domains.sec_modeling.model2_policy import runtime_policy_hash
from domains.sec_modeling.store import GraphStore

FORMS = {"10-K", "10-K/A", "10-Q", "10-Q/A", "8-K", "8-K/A"}


def load_manifest(path):
    content = path.read_bytes()
    manifest = json.loads(content)
    if manifest.get("version") != 1:
        raise ValueError("Unsupported SEC modeling manifest version")
    filings = [
        filing for filing in manifest["filings"] if filing.get("recentSp500") is True
    ]
    for filing in filings:
        if filing["formType"] not in FORMS or not re.fullmatch(
            r"[a-f0-9]{64}", filing["sourceHash"]
        ):
            raise ValueError("Invalid report form or pinned source hash")
    return hashlib.sha256(content).hexdigest(), filings


def matching_source(status):
    first = status["stages"].get("1")
    second = status["stages"].get("2")
    if (
        not first
        or first["sourceHash"] != status["sourceHash"]
        or type(first.get("searchableChunks")) is not int
    ):
        return None
    generation = first["generationId"]
    if (
        second
        and second["inputGenerationId"] == generation
        and second["sourceHash"] == first["sourceHash"]
    ):
        return None
    return generation


def company_name(client, filing):
    response = client.get(
        "/api/sec/modeling/filings",
        params={
            "cik": filing["cik"],
            "q": filing["accessionNo"],
            "limit": 2,
            "sourceStatus": "collected",
        },
    )
    response.raise_for_status()
    rows = response.json()["items"]
    matches = [
        row
        for row in rows
        if all(
            row[key] == filing[key]
            for key in ("cik", "accessionNo", "sourceHash", "formType")
        )
    ]
    if len(matches) != 1 or not isinstance(matches[0].get("companyName"), str):
        return None
    return matches[0]["companyName"]


def warm_with_capacity_retry(request, graph):
    for delay in (20, 45):
        try:
            return warm_lexical_extraction(request, graph)
        except ModelError as error:
            if "too many concurrent requests" not in str(error).lower():
                raise
            print(
                f"OAuth proxy is busy for {request.filing_id}; retrying in {delay}s",
                file=sys.stderr,
                flush=True,
            )
            sleep(delay)
    return warm_lexical_extraction(request, graph)


def run(manifest_hash, filings, journal, graph, client, limit):
    seen = {
        row["key"]
        for line in journal
        if (row := json.loads(line))["status"] == "extraction-warmed"
    }
    warmed = 0
    policy = runtime_policy_hash()
    for offset in range(0, len(filings), 100):
        page = graph.active_many(filings[offset : offset + 100])
        for filing in page:
            generation = matching_source(filing)
            if not generation:
                continue
            name = company_name(client, filing)
            if name is None:
                continue
            request = ModelingRequest(
                runId="extraction-warmup",
                executionToken="local-cache-only",
                cik=filing["cik"],
                accessionNo=filing["accessionNo"],
                sourceHash=filing["sourceHash"],
                inputGenerationId=generation,
                metadata={"companyName": name},
            )
            key = hashlib.sha256(
                json.dumps(
                    [
                        manifest_hash,
                        policy,
                        MODEL2_CHUNKER_VERSION,
                        request.extractionModel,
                        request.filing_id,
                        generation,
                        request.sourceHash,
                        name,
                    ]
                ).encode()
            ).hexdigest()
            if key in seen:
                continue
            chunks = warm_with_capacity_retry(request, graph)
            result = {
                "status": "extraction-warmed",
                "key": key,
                "manifest": manifest_hash,
                "filingId": request.filing_id,
                "inputGenerationId": generation,
                "chunks": chunks,
            }
            line = json.dumps(result)
            journal.write(line + "\n")
            journal.flush()
            os.fsync(journal.fileno())
            print(line, flush=True)
            seen.add(key)
            warmed += 1
            if warmed == limit:
                return warmed
    return warmed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--journal", type=Path, required=True)
    parser.add_argument("--bff-url", required=True, help="Loopback SEC BFF origin")
    parser.add_argument("--limit", type=int, help="Maximum newly warmed filings")
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be positive")
    bff = urlsplit(args.bff_url)
    if (
        bff.scheme not in {"http", "https"}
        or bff.hostname not in {"127.0.0.1", "localhost", "::1"}
        or bff.username is not None
        or bff.password is not None
        or bff.path not in {"", "/"}
        or bff.query
        or bff.fragment
    ):
        parser.error("--bff-url must be a loopback origin")
    manifest = args.manifest.resolve()
    journal_path = args.journal.resolve()
    if manifest == journal_path:
        parser.error("--journal must differ from --manifest")
    manifest_hash, filings = load_manifest(manifest)
    os.chdir(Path(__file__).resolve().parents[1])
    journal_path.parent.mkdir(parents=True, exist_ok=True)
    with os.fdopen(
        os.open(journal_path, os.O_RDWR | os.O_APPEND | os.O_CREAT, 0o600),
        "a+",
        encoding="utf-8",
    ) as journal:
        try:
            fcntl.flock(journal.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.error("Warmup journal is locked by another worker")
        journal.seek(0)
        graph = GraphStore()
        try:
            with httpx.Client(
                base_url=args.bff_url, timeout=20, trust_env=False
            ) as client:
                warmed = run(manifest_hash, filings, journal, graph, client, args.limit)
        finally:
            graph.close()
    print(json.dumps({"newlyWarmed": warmed}), flush=True)


if __name__ == "__main__":
    main()
