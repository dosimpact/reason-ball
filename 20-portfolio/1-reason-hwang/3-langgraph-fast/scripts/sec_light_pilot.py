"""Plan or execute a size-stratified, ten-filing SEC light profile pilot."""

import argparse
import fcntl
import hashlib
import json
import multiprocessing
import os
import statistics
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import httpx
from lxml import etree  # type: ignore[attr-defined]

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from domains.sec_modeling import model3
from domains.sec_modeling.classification import structured_model
from domains.sec_modeling.embedding import DIMENSIONS, INPUT_VERSION, MODEL
from domains.sec_modeling.light_extraction import PROFILE, extract_facts, select_metrics
from domains.sec_modeling.store import GraphStore

# Allocate the scarce amended forms first so the ten issuers can be distinct.
STRATA = {
    "10-Q/A": (0.5,),
    "10-K/A": (0.5,),
    "8-K/A": (0.5,),
    "10-K": (0.5,),
    "10-Q": (0.25, 0.75),
    "8-K": (0.125, 0.375, 0.625, 0.875),
}


def save_json(path, data):
    temporary = path.with_suffix(f".{os.getpid()}.tmp")
    temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    temporary.replace(path)


def select_sample(store, cohort):
    by_form = defaultdict(list)
    for start in range(0, len(cohort), 150):
        for record in store.active_many(cohort[start : start + 150]):
            first = record["stages"].get("1", {})
            if (
                first.get("sourceHash") == record["sourceHash"]
                and first.get("searchableChunks", 0) > 0
            ):
                by_form[record["formType"]].append(
                    {
                        **{
                            k: record[k]
                            for k in ("cik", "accessionNo", "formType", "sourceHash")
                        },
                        "inputGenerationId": first["generationId"],
                        "chunks": first["searchableChunks"],
                    }
                )

    sample, issuers = [], set()
    for form, quantiles in STRATA.items():
        ordered = sorted(by_form[form], key=lambda r: (r["chunks"], r["accessionNo"]))
        for q in quantiles:
            target = q * (len(ordered) - 1)
            candidates = (
                (abs(rank - target), rank, r)
                for rank, r in enumerate(ordered)
                if r["cik"] not in issuers
            )
            picked = min(candidates, default=None)
            if picked is None:
                raise ValueError(
                    f"Too few distinct issuers with active searchable Model 1 for {form}"
                )
            sample.append(picked[2])
            issuers.add(picked[2]["cik"])
    return sorted(sample, key=lambda r: -r["chunks"])


def verify_plan(plan, digest, cohort):
    pinned = {(r["cik"], r["accessionNo"]): r for r in cohort}
    rows = plan["filings"]
    if (
        plan["manifestSha256"] != digest
        or plan["profile"] != PROFILE
        or plan["model"] != structured_model()
        or len({r["cik"] for r in rows}) != 10
        or Counter(r["formType"] for r in rows)
        != {k: len(v) for k, v in STRATA.items()}
    ):
        raise ValueError(
            "Saved pilot plan is inconsistent with this manifest or profile"
        )
    for row in rows:
        entry = pinned[(row["cik"], row["accessionNo"])]
        if any(entry[k] != row[k] for k in ("sourceHash", "formType")):
            raise ValueError("Saved pilot plan has a mismatched source")


def legacy_heads(store, filing_id):
    return {str(i): (store.active(filing_id, i) or {}).get("id") for i in (1, 2, 3)}


def inputs(store, row, filing_id):
    details = store.query(
        "MATCH (c:Company)-[:FILED]->(f:Filing {id:$filing}) "
        "RETURN c.ticker AS ticker,f.filingDate AS filed",
        filing=filing_id,
    )
    if len(details) != 1 or not details[0]["ticker"]:
        raise ValueError("Missing unambiguous ticker or filing")
    source = store.active(filing_id, 1) or {}
    if (source.get("id"), source.get("sourceHash"), source.get("searchableChunks")) != (
        row["inputGenerationId"],
        row["sourceHash"],
        row["chunks"],
    ):
        raise ValueError("Model 1 input changed since sample selection")
    chunks = store.query(
        """MATCH (v:SecVector {generationId:$generation,filingId:$filing,kind:'chunk'})
        RETURN v.id AS id,v.text AS text,v.metadata AS metadata,
        v.gemmaModel=$model AND v.gemmaInputVersion=$version AND size(v.gemmaEmbedding)=$dims AS compatible
        ORDER BY v.id""",
        generation=row["inputGenerationId"],
        filing=filing_id,
        model=MODEL,
        version=INPUT_VERSION,
        dims=DIMENSIONS,
    )
    if len(chunks) != row["chunks"] or not all(c.pop("compatible") for c in chunks):
        raise ValueError("Model 1 chunk count or Gemma signature mismatch")
    for chunk in chunks:
        meta = json.loads(chunk.pop("metadata"))
        chunk["itemId"] = meta.get("itemId") or meta["source"]["metadata"]["itemId"]
    return details[0], chunks


def financial_facts(client, row, filing_date):
    cik, accession = row["cik"], row["accessionNo"]
    source = client.get(f"/api/sec/filings/{cik}/{accession}/content")
    source.raise_for_status()
    if hashlib.sha256(source.content).hexdigest() != row["sourceHash"]:
        raise ValueError("Collector source differs from manifest")
    query = {
        "cik": cik,
        "since": filing_date,
        "until": filing_date,
        "formType": row["formType"],
        "hasContent": "true",
        "includeAmendments": "false",
        "pageSize": 500,
    }
    catalog = client.get("/api/sec/filings", params=query)
    catalog.raise_for_status()
    matches = [
        m
        for m in catalog.json()["items"]
        if (m["cik"], m["accessionNo"]) == (cik, accession)
    ]
    if (
        len(matches) != 1
        or matches[0]["checksum"] != row["sourceHash"]
        or matches[0]["formType"] != row["formType"]
    ):
        raise ValueError("Collector filing metadata differs from manifest")
    meta = matches[0]
    html = source.content.decode("utf-8")
    parsed = model3._filing_facts(html, meta["filingUrl"])
    issuer = (
        model3._validate_filing_facts(
            parsed,
            cik,
            row["formType"],
            meta["reportDate"],
            filing_date=meta["filingDate"],
            accession_no=accession,
            source_url=meta["filingUrl"],
            source_html=html,
            accepted_at=meta["acceptedAt"],
        )
        if parsed
        else []
    )
    records = select_metrics(issuer)
    if records:
        document = etree.fromstring(
            source.content,
            etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True),
        )
        for fact in records:
            elements = document.getroottree().xpath(fact["sourceXPath"])
            if (
                len(elements) != 1
                or elements[0].get("contextRef")
                not in fact["context"]["sourceContextIds"]
                or (elements[0].get("name") or "").split(":")[-1] != fact["localName"]
            ):
                raise ValueError(
                    "XBRL fact cannot be resolved to the original concept and context"
                )
    return records, len(parsed)


def verify_lexical(store, filing_id, chunks, facts):
    from domains.sec_modeling.light_store import light_facts_for_chunks

    rows_by_id = {c["id"]: c for c in chunks}
    actual = set()
    fact_ids = set()
    for pos in range(0, len(chunks), 24):
        readback = light_facts_for_chunks(
            store, filing_id, [c["id"] for c in chunks[pos : pos + 24]]
        )
        for record in readback:
            chunk = rows_by_id[record["chunkId"]]
            if (
                chunk["itemId"] != record["itemId"]
                or not record["sourceUrl"]
                or chunk["text"][record["start"] : record["end"]] != record["quote"]
            ):
                raise ValueError("Unresolvable published lexical citation")
            fact_ids.add(record["factId"])
            actual.add(
                tuple(
                    record[k]
                    for k in (
                        "subject",
                        "predicate",
                        "object",
                        "topic",
                        "chunkId",
                        "start",
                        "end",
                    )
                )
            )
    if facts is None:
        return len(fact_ids), len(actual)
    wanted = {
        (
            f["subject"],
            f["predicate"],
            f["object"],
            f["topic"],
            e["chunkId"],
            e["start"],
            e["end"],
        )
        for f in facts
        for e in f["evidence"]
    }
    if actual != wanted:
        raise ValueError(
            f"Published evidence differs from extraction ({len(actual)} vs {len(wanted)})"
        )
    return len(fact_ids), len(actual)


def process_filing(row, bff, output, submitted=None):
    """Publish and verify both stages for one pinned filing. Safe to retry a partial run."""
    if structured_model() != "gpt-6-luna":
        raise ValueError("light-v1 requires gpt-6-luna")
    from domains.sec_modeling.light_store import (
        active_light,
        light_xbrl_facts,
        publish_light,
    )

    start = time.perf_counter()
    filing_id = f"filing:{row['cik']}:{row['accessionNo']}"
    report = dict(row, queueSeconds=start - submitted if submitted is not None else 0)
    path = output / (row["accessionNo"] + ".json")
    os.environ["SEC_BENCHMARK_SCOPE"] = filing_id
    with (
        closing(GraphStore()) as store,
        httpx.Client(base_url=bff, timeout=60, trust_env=False) as client,
    ):
        before = legacy_heads(store, filing_id)
        options = {
            "filing_id": filing_id,
            "input_generation_id": row["inputGenerationId"],
            "source_hash": row["sourceHash"],
        }
        details, chunks = inputs(store, row, filing_id)
        report.update(
            ticker=details["ticker"], inputSeconds=time.perf_counter() - start
        )
        cache = output / (row["accessionNo"] + ".extraction.json")
        ts = time.perf_counter()
        key = [
            filing_id,
            row["sourceHash"],
            row["inputGenerationId"],
            PROFILE,
            structured_model(),
        ]
        active = active_light(store, filing_id, 2)
        facts = None
        report.update(
            usedCheckpoint=False,
            reusedPublication=bool(active),
            batches=0,
            proposed=None,
            accepted=None,
            rejected=None,
        )
        if active:
            second = active["id"]
            report.update(extractionSeconds=0, m2PublicationSeconds=0)
        else:
            if cache.exists():
                saved = json.loads(cache.read_text())
                if saved["key"] != key:
                    raise ValueError(
                        "Extraction checkpoint has a different input, model or profile"
                    )
                extraction = saved["result"]
                report["usedCheckpoint"] = True
            else:
                extraction = extract_facts(details["ticker"], chunks)
                save_json(cache, {"key": key, "result": extraction})
            facts = extraction["facts"]
            report.update(
                {
                    k: extraction[k]
                    for k in ("batches", "proposed", "accepted", "rejected")
                }
            )
            report["extractionSeconds"] = time.perf_counter() - ts
            ts = time.perf_counter()
            second = publish_light(store, stage=2, records=facts, **options)
            report["m2PublicationSeconds"] = time.perf_counter() - ts
        ts = time.perf_counter()
        fact_count, evidence_count = verify_lexical(store, filing_id, chunks, facts)
        if active and fact_count != active["recordCount"]:
            raise ValueError("Incomplete previously published lightweight graph")
        report.update(
            m2ReadbackSeconds=time.perf_counter() - ts,
            lexicalFacts=fact_count,
            verifiedEvidence=evidence_count,
        )
        ts = time.perf_counter()
        metrics, parsed_count = financial_facts(client, row, details["filed"])
        report["m3InputAndArelleSeconds"] = time.perf_counter() - ts
        ts = time.perf_counter()
        third = publish_light(store, stage=3, records=metrics, **options)
        report["m3PublicationSeconds"] = time.perf_counter() - ts
        ts = time.perf_counter()
        readback = light_xbrl_facts(store, filing_id)

        def as_multiset(records):
            return Counter(json.dumps(record, sort_keys=True) for record in records)

        if as_multiset(readback) != as_multiset(metrics):
            raise ValueError("Published XBRL differs from validated metrics")
        for stage, generation in ((2, second), (3, third)):
            if (active_light(store, filing_id, stage) or {}).get("id") != generation:
                raise ValueError("Lightweight publication missing on readback")
        if before != legacy_heads(store, filing_id):
            raise ValueError("A legacy publication pointer changed during this pilot")
        report.update(
            m3ReadbackSeconds=time.perf_counter() - ts,
            parsedXbrl=parsed_count,
            selectedXbrl=len(metrics),
            legacyHeads=before,
            lightGenerations={"2": second, "3": third},
            elapsedSeconds=time.perf_counter() - start,
        )
        save_json(path, report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--bff", default="http://127.0.0.1:33064")
    parser.add_argument("--workers", type=int, choices=(1, 2, 3), default=3)
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Publish only the ten planned filings in the isolated profile",
    )
    args = parser.parse_args()
    raw = args.manifest.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != args.manifest_sha256:
        parser.error("Manifest SHA-256 mismatch")
    manifest = json.loads(raw)
    if manifest.get("version") != 1:
        parser.error("Unsupported manifest version")
    cohort = [r for r in manifest["filings"] if r.get("recentSp500") is True]
    args.output.mkdir(parents=True, exist_ok=True)
    args.output = args.output.resolve()
    with (args.output / "pilot.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return run_plan(args, manifest, digest, cohort)


def run_plan(args, manifest, digest, cohort):
    plan_file = args.output / "plan.json"
    if plan_file.exists():
        plan = json.loads(plan_file.read_text())
    else:
        with closing(GraphStore()) as store:
            sample = select_sample(store, cohort)
        plan = {
            "manifestSha256": digest,
            "asOf": manifest["asOf"],
            "profile": PROFILE,
            "model": structured_model(),
            "filings": sample,
        }
        verify_plan(plan, digest, cohort)
        save_json(plan_file, plan)
    verify_plan(plan, digest, cohort)
    print(f"Ten filings pinned in {plan_file}", flush=True)
    if not args.execute:
        return 0
    from domains.sec_modeling.benchmark_usage import benchmark_preflight

    os.environ.setdefault("SEC_EXTRACTION_BASE_URL", "http://127.0.0.1:2890/v1")
    os.environ.setdefault("SEC_CLASSIFICATION_PROVIDER", "oauth-responses")
    os.environ["SEC_BENCHMARK_USAGE_DIR"] = str(args.output / "telemetry")
    benchmark_preflight()
    started = datetime.now(UTC)
    start = time.perf_counter()
    results, errors = [], []
    with ProcessPoolExecutor(
        max_workers=args.workers, mp_context=multiprocessing.get_context("spawn")
    ) as executor:
        jobs = {
            executor.submit(process_filing, row, args.bff, args.output, start): row
            for row in plan["filings"]
        }
        for job in as_completed(jobs):
            row = jobs[job]
            exc = job.exception()
            if exc is not None:
                errors.append({"accession": row["accessionNo"], "error": str(exc)})
                print(row["accessionNo"], "FAILED", str(exc), flush=True)
            else:
                result = job.result()
                results.append(result)
                print(
                    result["ticker"],
                    result["formType"],
                    round(result["elapsedSeconds"], 2),
                    "seconds",
                    flush=True,
                )
    elapsed = time.perf_counter() - start
    report = {
        "startedAt": started.isoformat(),
        "finishedAt": datetime.now(UTC).isoformat(),
        "wallSeconds": elapsed,
        "workers": args.workers,
        "manifestSha256": digest,
        "profile": PROFILE,
        "meanFilingSeconds": statistics.mean(r["elapsedSeconds"] for r in results)
        if results
        else None,
        "results": sorted(results, key=lambda r: r["accessionNo"]),
        "errors": errors,
    }
    save_json(args.output / f"report-{started:%Y%m%dT%H%M%S%fZ}.json", report)
    save_json(args.output / "report.json", report)
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
