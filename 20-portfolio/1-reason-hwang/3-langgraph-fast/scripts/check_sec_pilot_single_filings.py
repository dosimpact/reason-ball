"""Measure pilot retrieval for one fixed filing at a time with the existing bilingual gold."""
import argparse
import json
from collections import defaultdict
from pathlib import Path

from benchmark_sec_lexical_pilot import ASSETS, copy_embedding_cache
from validate_sec_retrieval import normalize

from domains.sec_modeling import lexical_pilot as pilot
from domains.sec_modeling.benchmark_usage import benchmark_preflight
from domains.sec_modeling.embedding import embed_queries
from domains.sec_modeling.store import GraphStore


def run(args):
    benchmark_preflight()
    gold = json.loads((ASSETS / "retrieval-gold.json").read_text())["questions"]
    aliases = json.loads((ASSETS / "industry-pilot-aliases.json").read_text())
    questions = defaultdict(list)
    for question in gold:
        questions[question["accessionNo"]].append(question)
    corpus = {}
    for accession in questions:
        source = json.loads((args.sources / f"{accession}.json").read_text())
        fid = f"filing:{source['cik']}:{accession}"
        corpus[fid] = dict(checksum=source["checksum"], date=source["filingDate"], ticker=source["ticker"])
    store = GraphStore()
    try:
        copy_embedding_cache(store, args.primary_env, args.sources, corpus)
        vectors = dict(zip((q["id"] for q in gold), embed_queries([q["query"] for q in gold]), strict=True))
        results = []
        for fid, filing in corpus.items():
            arm = "sec-single-" + filing["ticker"].lower()
            if not store.records("sec-pilot:" + arm, "PilotManifest"):
                pilot.build(store, arm, [fid], aliases, source_dir=args.sources, corpus=corpus)
            if not store.records("sec-pilot:" + arm, "PilotManifest")[0]["structured"]:
                pilot.augment_structured(store, arm, cache_dir=args.sources / "edge-cache", workers=3)
            generation = arm + "-v2"
            if not store.records("sec-pilot:" + generation, "PilotManifest"):
                pilot.clone_generation(store, generation, arm)
            for q in questions[fid.split(":")[-1]]:
                needles = q["evidenceContains"]
                if isinstance(needles, str):
                    needles = [needles]
                for mode in "ABC":
                    request = pilot.PilotQuery(generationId=generation, mode=mode, query=q["query"],
                                               asOf=filing["date"], topK=10)
                    hits = pilot.search(store, request, query_vector=vectors[q["id"]])["items"]
                    matched = []
                    wrong = unresolved = 0
                    for rank, hit in enumerate(hits, 1):
                        resolved = pilot.evidence(store, generation, hit["id"])
                        wrong += resolved["filingId"] != fid
                        unresolved += not bool(resolved.get("text"))
                        if any(normalize(n) in normalize(resolved["text"]) for n in needles):
                            matched.append(rank)
                    results.append(dict(id=q["id"], mode=mode, filing=fid, matchedRanks=matched,
                                        returned=len(hits), wrongFiling=wrong, unresolved=unresolved))
            args.output.write_text(json.dumps(results, indent=2) + "\n")
    finally:
        store.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources", type=Path, required=True)
    parser.add_argument("--primary-env", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    run(parser.parse_args())
