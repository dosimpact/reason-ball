"""Build and score the frozen SEC industry pilot in a separate Neo4j instance."""

from __future__ import annotations

import argparse
import json
import os
from collections import defaultdict
from pathlib import Path
from statistics import mean, quantiles
from time import monotonic
from urllib.parse import urlsplit

from dotenv import dotenv_values
from neo4j import READ_ACCESS, GraphDatabase

from domains.sec_modeling import lexical_pilot as pilot
from domains.sec_modeling.benchmark_usage import benchmark_preflight, usage_enabled
from domains.sec_modeling.embedding import (
    DIMENSIONS,
    INPUT_VERSION,
    MODEL,
    embed_queries,
    embedding_cache_key,
)
from domains.sec_modeling.store import GraphStore
from settings import get_settings

ASSETS = Path(__file__).resolve().parents[2] / "assets/sec-modeling"
REGRESSION_PATHS = {
    "/api/sec-analysis/search",
    "/api/sec-analysis/evidence/{evidence_id:path}",
}


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def corpus():
    return {
        f"filing:{row['cik']}:{row['accession']}": row
        for row in read_json(ASSETS / "industry-pilot-corpus.json")["filings"]
    }


def copy_embedding_cache(store, env_path, source_dir, filings):
    env = dotenv_values(env_path)
    primary_uri = env["NEO4J_URI"]
    source_address = urlsplit(primary_uri)
    target_address = urlsplit(get_settings().neo4j_uri)
    loopback = {"localhost", "127.0.0.1", "::1"}
    if source_address.netloc == target_address.netloc or (
        source_address.hostname in loopback
        and source_address.port == target_address.port
    ):
        raise ValueError("Cache source and pilot database must be distinct")
    keys = {
        embedding_cache_key(row["text"])
        for filing, expected in filings.items()
        for row in pilot._source_chunks(filing, source_dir, expected)
    }
    copied = 0
    ordered = sorted(keys)
    with (
        GraphDatabase.driver(
            primary_uri, auth=(env["NEO4J_USER"], env["NEO4J_PASSWORD"])
        ) as primary,
        primary.session(
            database=env.get("NEO4J_DATABASE", "neo4j"), default_access_mode=READ_ACCESS
        ) as session,
    ):
        for offset in range(0, len(ordered), 64):
            rows = session.run(
                """UNWIND $keys AS key
                MATCH (vector:SecVector {gemmaCacheKey:key})
                WHERE vector.gemmaModel=$model AND vector.gemmaInputVersion=$version
                  AND size(vector.gemmaEmbedding)=$dimensions
                RETURN key,head(collect(vector.gemmaEmbedding)) AS embedding""",
                keys=ordered[offset : offset + 64], model=MODEL, version=INPUT_VERSION, dimensions=DIMENSIONS,
            ).data()
            if not rows:
                continue
            store.query(
                """UNWIND $rows AS row
                MERGE (vector:SecVector {id:'pilot-cache:'+row.key})
                ON CREATE SET vector.gemmaCacheKey=row.key,
                vector.gemmaModel=$model, vector.gemmaInputVersion=$version,
                vector.gemmaEmbedding=row.embedding""",
                rows=rows, model=MODEL, version=INPUT_VERSION,
            )
            copied += len(rows)
    return {"requestedKeys": len(keys), "copiedKeys": copied}


def normalize(text):
    return " ".join(text.casefold().split())


def score_question(store, generation, question, mode, query_vector):
    request = pilot.PilotQuery(
        generationId=generation,
        mode=mode,
        query=question["prompt"],
        asOf=question["asOf"],
        forms=question.get("forms", ["10-K"]),
        topK=10,
    )
    started = monotonic()
    response = pilot.search(store, request, query_vector=query_vector)
    elapsed = monotonic() - started
    anchors = question["required"]
    ranks = [None] * len(anchors)
    wrong_date_or_form = 0
    for rank, hit in enumerate(response["items"], 1):
        wrong_date_or_form += int(
            hit["filingDate"] > question["asOf"]
            or bool(request.forms and hit["form"] not in request.forms)
        )
        excerpt = normalize(hit["text"])
        for index, anchor in enumerate(anchors):
            if (
                hit["filingId"].endswith(":" + anchor["accession"])
                and normalize(hit["ticker"]) == normalize(anchor["issuer"])
                and normalize(anchor["quote"]) in excerpt
                and ranks[index] is None
            ):
                ranks[index] = rank
    first_rank = min((rank for rank in ranks if rank is not None), default=None)
    return {
        "id": question["id"],
        "group": question["group"],
        "mode": mode,
        "asOf": question["asOf"],
        "anchorRanks": ranks,
        "matchedAnchors": sum(rank is not None for rank in ranks),
        "reciprocalRank": 1 / first_rank if first_rank else 0,
        "allAnchorsFound": all(rank is not None for rank in ranks),
        "wrongDateOrForm": wrong_date_or_form,
        "seconds": elapsed,
        "response": response,
    }


def summarize(rows):
    question_count = len(rows)
    anchor_count = sum(len(row["anchorRanks"]) for row in rows)
    matched = sum(row["matchedAnchors"] for row in rows)
    return {
        "questions": question_count,
        "completeQuestions": sum(row["allAnchorsFound"] for row in rows),
        "anyAnchorQuestions": sum(row["matchedAnchors"] > 0 for row in rows),
        "matchedAnchors": matched,
        "anchors": anchor_count,
        "anchorRecallAt10": matched / anchor_count,
        "completeQuestionRecallAt10": mean(row["allAnchorsFound"] for row in rows),
        "mrrAt10": mean(row["reciprocalRank"] for row in rows),
        "meanSeconds": mean(row["seconds"] for row in rows),
        "p95Seconds": quantiles(
            [row["seconds"] for row in rows], n=20, method="inclusive"
        )[-1],
        "meanDistinctFilings": mean(
            len({hit["filingId"] for hit in row["response"]["items"]}) for row in rows
        ),
        "returnedSharedEntityPaths": sum(
            path["kind"] == "shared_entity"
            for row in rows
            for hit in row["response"]["items"]
            for path in hit["paths"]
        ),
        "returnedDirectedPaths": sum(
            path["kind"] == "filing_statement"
            for row in rows
            for hit in row["response"]["items"]
            for path in hit["paths"]
        ),
        "returnedEvidence": sum(len(row["response"]["items"]) for row in rows),
        "wrongDateOrForm": sum(row["wrongDateOrForm"] for row in rows),
    }


def query_vectors(questions, path):
    cached = read_json(path) if path.exists() else {}
    keys = {embedding_cache_key(question["prompt"], query=True): question["prompt"] for question in questions}
    missing = {key: query for key, query in keys.items() if key not in cached}
    if missing:
        cached.update(zip(missing, embed_queries(list(missing.values())), strict=True))
        path.parent.mkdir(parents=True, exist_ok=True)
        staged = path.with_suffix(".pending")
        staged.write_text(json.dumps(cached), encoding="utf-8")
        staged.replace(path)
    return {query: cached[key] for key, query in keys.items()}


def evaluate(store, args):
    questions = read_json(args.gold)
    if len(questions) != 30 or len({row["id"] for row in questions}) != 30:
        raise ValueError("The frozen exercise requires 30 unique questions")
    vectors = query_vectors(questions, args.query_cache)
    by_mode = defaultdict(list)
    args.output.mkdir(parents=True, exist_ok=True)
    with (args.output / "retrieval.jsonl").open("w", encoding="utf-8") as output:
        for question in questions:
            for mode in args.modes:
                row = score_question(
                    store,
                    args.generation_id,
                    question,
                    mode,
                    vectors[question["prompt"]],
                )
                by_mode[mode].append(row)
                output.write(json.dumps(row, ensure_ascii=False) + "\n")
                output.flush()
    report = {
        mode: {
            "overall": summarize(rows),
            "byGroup": {
                group: summarize([row for row in rows if row["group"] == group])
                for group in sorted({row["group"] for row in rows})
            },
        }
        for mode, rows in by_mode.items()
    }
    (args.output / "metrics.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


def single_filing_regression(output):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from validate_sec_retrieval import run

    from server.routers.sec_modeling import router

    app = FastAPI()
    app.router.routes.extend(
        route for route in router.routes if route.path in REGRESSION_PATHS
    )
    with TestClient(
        app, headers={"X-Sec-Modeling-Key": os.environ["SEC_MODELING_KEY"]}
    ) as client:
        result = run(client, read_json(ASSETS / "retrieval-gold.json"))
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"status": result["status"], **result["summary"]}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--generation-id", default="sec-industry-v1")
    tasks = parser.add_subparsers(dest="task", required=True)
    build = tasks.add_parser("build")
    build.add_argument("--source-dir", required=True, type=Path)
    build.add_argument("--primary-env", type=Path)
    build.add_argument("--cache-dir", type=Path)
    build.add_argument("--structured", action="store_true")
    score = tasks.add_parser("score")
    score.add_argument("--modes", nargs="+", choices=["A", "B", "C"], required=True)
    score.add_argument("--output", type=Path, required=True)
    score.add_argument("--gold", type=Path, default=ASSETS / "industry-pilot-gold.json")
    score.add_argument("--query-cache", type=Path, required=True)
    augment = tasks.add_parser("augment")
    augment.add_argument("--cache-dir", type=Path, required=True)
    regression = tasks.add_parser("single-filing-regression")
    regression.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not usage_enabled():
        parser.error("Set a shared SEC_BENCHMARK_USAGE_DIR before provider requests")
    benchmark_preflight()
    if args.task == "single-filing-regression":
        single_filing_regression(args.output)
        return
    target = urlsplit(get_settings().neo4j_uri)
    if target.hostname not in {"localhost", "127.0.0.1", "::1"} or target.port != 32779:
        parser.error("Use the isolated pilot Neo4j on loopback port 32779")
    with_store = GraphStore()
    try:
        if args.task == "build":
            with_store.initialize()
            filings = corpus()
            copied = (
                copy_embedding_cache(
                    with_store, args.primary_env, args.source_dir, filings
                )
                if args.primary_env
                else None
            )
            if copied:
                print(json.dumps({"embeddingCacheCopy": copied}), flush=True)
            result = pilot.build(
                with_store,
                args.generation_id,
                list(filings),
                read_json(ASSETS / "industry-pilot-aliases.json"),
                structured=args.structured,
                source_dir=args.source_dir,
                corpus=filings,
                cache_dir=args.cache_dir,
            )
        elif args.task == "augment":
            result = pilot.augment_structured(
                with_store, args.generation_id, args.cache_dir
            )
        else:
            result = evaluate(with_store, args)
        print(json.dumps(result, ensure_ascii=False), flush=True)
    finally:
        with_store.close()


if __name__ == "__main__":
    main()
