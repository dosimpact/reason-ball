"""Run paired, source-grounded SEC answers against an isolated pilot database."""

import argparse
import json
import os
import random
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlparse

from openai import OpenAI

from domains.sec_modeling.lexical_pilot import PilotQuery, _source_chunks, build, search
from domains.sec_modeling.store import GraphStore

ASSETS = Path(__file__).resolve().parents[2] / "assets" / "sec-modeling"
MODEL = "gpt-6.2-sol"
INSTRUCTIONS = (
    "SEC 공시 검증 분석가로서 주어진 발췌만 근거로 한국어로 답변하세요. "
    "주장마다 해당 발췌 번호 [1] 형식으로 인용하세요. "
    "공시일과 맥락을 확인하고, 공통 맥락으로 직접 거래, 의존 관계, "
    "인과관계를 추정하지 마세요. 근거가 부족하면 어떤 사실을 확인할 수 없는지 밝히세요."
)
CONTEXT_CHARS = 12_000
CHUNK_CHARS = 1_200
TOP_K = 10


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def source_corpus(source):
    corpus = {
        f"filing:{filing['cik']}:{filing['accession']}": filing
        for filing in read(ASSETS / "industry-pilot-corpus.json")["filings"]
    }
    return corpus, {
        row["id"]: row
        for filing_id, filing in corpus.items()
        for row in _source_chunks(filing_id, source, filing)
    }


def normalize(text):
    return " ".join(text.casefold().split())


def verify_rubric(cases, corpus):
    for case in cases:
        for expected in case["required"]:
            if not any(
                row["ticker"] == expected["issuer"]
                and row["filingId"].endswith(expected["accession"])
                and row["filingDate"] <= case["asOf"]
                and row["form"] in case["forms"]
                and normalize(expected["quote"]) in normalize(row["text"])
                for row in corpus.values()
            ):
                raise ValueError(f"Missing in-scope source for {case['id']}: {expected}")


def evidence_rows(items):
    rows = []
    for item in items:
        excerpt = item.get("excerpt") or item["text"]
        offset = item["text"].find(excerpt)
        start = max(0, offset - (CHUNK_CHARS - len(excerpt)) // 2)
        start = min(start, max(0, len(item["text"]) - CHUNK_CHARS))
        rows.append({
            "id": item["vectorId"],
            "issuer": item["ticker"],
            "accession": item["filingId"].split(":")[-1],
            "date": item["filingDate"],
            "item": item["itemCode"],
            "source": item["sourceUrl"],
            "excerpt": item["text"][start:start + CHUNK_CHARS],
        })
    return rows


def response(case, retrieval, base_url):
    evidence = evidence_rows(retrieval["items"])
    header_budget = CONTEXT_CHARS - sum(
        len(f"[{i}] {row['issuer']} {row['date']} Item {row['item']}\n") + 2
        for i, row in enumerate(evidence, 1)
    )
    budget = header_budget // max(len(evidence), 1)
    contexts = []
    for i, row in enumerate(evidence, 1):
        row["excerpt"] = row["excerpt"][:budget]
        contexts.append(f"[{i}] {row['issuer']} {row['date']} Item {row['item']}\n{row['excerpt']}")
    context = "\n\n".join(contexts)
    assert len(context) <= CONTEXT_CHARS
    prompt = f"정보 기준일 {case['asOf']}\n질문 {case['prompt']}\n\n{context}"
    started = time.monotonic()
    with OpenAI(base_url=base_url, api_key=os.environ.get("SEC_EXTRACTION_API_KEY", "local-proxy"),
                timeout=120, max_retries=0) as client:
        answer = client.responses.create(
            model=MODEL, instructions=INSTRUCTIONS, input=prompt,
            reasoning={"effort": "low"}, max_output_tokens=1500, store=False,
        )
    if answer.status != "completed" or not answer.output_text:
        raise ValueError(f"OAuth answer failed for {case['id']}: {answer.status}")
    return {
        "answer": answer.output_text,
        "evidence": evidence,
        "usage": answer.usage.model_dump(),
        "model": answer.model,
        "contextChars": len(context),
        "answerSeconds": round(time.monotonic() - started, 3),
    }


def isolated_store():
    endpoint = urlparse(os.environ["NEO4J_URI"])
    if endpoint.hostname != "127.0.0.1" or endpoint.port in {None, 2971, 7687}:
        raise ValueError("Set NEO4J_URI to a separately allocated, disposable loopback Bolt port")
    return GraphStore()


def run(args, corpus):
    cases = read(args.cases)
    verify_rubric(cases, corpus)
    args.output.mkdir(parents=True, exist_ok=False)
    blind = []
    reveal = {}
    randomizer = random.Random(20261206)
    with ThreadPoolExecutor(max_workers=4) as pool:
        for case in cases:
            modes = ["A", "B"]
            randomizer.shuffle(modes)
            pair = {"id": case["id"], "prompt": case["prompt"], "arms": {}}
            jobs = []
            store = isolated_store()
            try:
                for label, mode in zip(("X", "Y"), modes, strict=True):
                    started = time.monotonic()
                    retrieval = search(store, PilotQuery(
                        generationId=args.generation, mode=mode, query=case["prompt"],
                        asOf=case["asOf"], forms=case["forms"], topK=TOP_K,
                    ))
                    latency = round(time.monotonic() - started, 3)
                    reveal[f"{case['id']}/{label}"] = {
                        "mode": mode, "searchSeconds": latency, "trace": retrieval["trace"],
                        "results": [
                            {"id": item["vectorId"], "ranks": item["ranks"], "paths": item["paths"]}
                            for item in retrieval["items"]
                        ],
                    }
                    jobs.append((label, pool.submit(response, case, retrieval, args.oauth_url)))
            finally:
                store.close()
            for label, job in jobs:
                result = job.result()
                pair["arms"][label] = {
                    key: result[key] for key in ("answer", "evidence")
                }
                reveal[f"{case['id']}/{label}"].update({
                    key: result[key] for key in ("usage", "model", "contextChars", "answerSeconds")
                })
            blind.append(pair)
            write(args.output / "blind.json", blind)
            write(args.output / "reveal.json", reveal)
            print(case["id"], "paired answers", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("build", "run", "verify-rubric"))
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--generation", default="sec-gemma-graph")
    parser.add_argument("--cases", type=Path, default=ASSETS / "gemma-graph-development.json")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--oauth-url", default="http://127.0.0.1:2890/v1")
    args = parser.parse_args()
    filings, corpus = source_corpus(args.source)
    if args.command == "verify-rubric":
        verify_rubric(read(args.cases), corpus)
        print(len(corpus), "source chunks verified")
    elif args.command == "build":
        verify_rubric(read(args.cases), corpus)
        store = isolated_store()
        try:
            store.initialize()
            manifest = build(
                store, args.generation, list(filings),
                read(ASSETS / "industry-pilot-aliases.json"), source_dir=args.source,
                corpus=filings, ranking_policy="evidence-context/2",
            )
        finally:
            store.close()
        print(json.dumps(manifest, ensure_ascii=False, indent=2))
    else:
        if not args.output:
            parser.error("run requires --output")
        run(args, corpus)


if __name__ == "__main__":
    main()
