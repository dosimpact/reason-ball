"""Resume the pinned recent S&P 500 SEC light-v1 cohort. Preview is read-only."""

import argparse
import fcntl
import hashlib
import json
import multiprocessing
import os
import re
import time
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from contextlib import closing
from pathlib import Path

import httpx

from scripts.sec_light_pilot import PROFILE, GraphStore, process_filing

DATA = Path(__file__).resolve().parents[2] / ".tmp/sec-modeling-bulk-20261208"
MANIFEST_SHA256 = "34991c7facd27e4b698f6d26fce6466ceeec4a47a83ef0677aa55a818a4270ae"
QUERY = """
UNWIND $filings AS input
MATCH (p:SecPublication {id:input.fid+':1'})-[:ACTIVE]->(base:SecGeneration {stage:1})
WHERE base.filingId=input.fid AND base.sourceHash=input.sha AND base.searchableChunks>0
OPTIONAL MATCH (p)-[:LIGHT_PROFILE]->(s:SecLightPublication {profile:$profile})
    -[:LIGHT_ACTIVE]->(g:SecLightGeneration {profile:$profile})-[:USES_SOURCE]->(base)
WHERE g.filingId=input.fid AND g.sourceHash=input.sha AND g.inputGenerationId=base.id
    AND s.stage=g.stage AND g.stage IN [2,3]
RETURN input.fid AS fid,base.id AS generation,base.searchableChunks AS chunks,
    collect(g{.stage,.id}) AS heads
"""


def load_cohort(directory):
    raw = (directory / "manifest.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != MANIFEST_SHA256:
        raise ValueError("Pinned manifest checksum differs")
    manifest = json.loads(raw)
    cohort = [r for r in manifest["filings"] if r.get("recentSp500") is True]
    if (
        manifest["version"] != 1
        or len(cohort) != 6853
        or len({r["accessionNo"] for r in cohort}) != len(cohort)
    ):
        raise ValueError("Unexpected recent S&P 500 cohort")
    return cohort


def verified_report(source, heads, directories):
    if set(heads) != {"2", "3"}:
        return False
    for directory in directories:
        path = directory / (source["accessionNo"] + ".json")
        if path.is_file():
            report = json.loads(path.read_text())
            if (
                all(
                    report.get(k) == source[k]
                    for k in ("cik", "accessionNo", "sourceHash", "inputGenerationId")
                )
                and report.get("lightGenerations") == heads
            ):
                return True
    return False


def pending_filings(cohort, directories):
    pending = []
    with closing(GraphStore()) as store:
        for start in range(0, len(cohort), 200):
            by_id = {
                f"filing:{r['cik']}:{r['accessionNo']}": r
                for r in cohort[start : start + 200]
            }
            inputs = [
                {"fid": fid, "sha": row["sourceHash"]} for fid, row in by_id.items()
            ]
            rows = store.query(QUERY, filings=inputs, profile=PROFILE)
            if len(rows) != len(by_id) or {r["fid"] for r in rows} != by_id.keys():
                raise ValueError(
                    "Missing or ambiguous searchable Model 1 source for pinned cohort"
                )
            for row in rows:
                source = dict(
                    by_id[row["fid"]],
                    inputGenerationId=row["generation"],
                    chunks=row["chunks"],
                )
                heads = {str(h["stage"]): h["id"] for h in row["heads"]}
                if len(heads) != len(row["heads"]):
                    raise ValueError(f"Ambiguous light publication for {row['fid']}")
                if not verified_report(source, heads, directories):
                    pending.append(source)
    return pending


def process_with_retry(row, bff, output):
    for delay in (15, 60, None):
        try:
            return process_filing(row, bff, output)
        except (httpx.TransportError, httpx.HTTPStatusError, ValueError) as exc:
            if isinstance(exc, httpx.HTTPStatusError):
                transient = exc.response.status_code in {429, 500, 502, 503, 504}
            else:
                transient = isinstance(exc, httpx.TransportError) or re.fullmatch(
                    r"SEC OAuth classifier failed with HTTP (429|500|502|503|504)",
                    str(exc),
                )
            if not transient or delay is None:
                raise
            print(f"{row['accessionNo']} retry in {delay}s", flush=True)
            time.sleep(delay)


def process_pending(pending, bff, output, workers):
    """Defer malformed filing responses and stop new work on other failures."""
    from domains.sec_modeling.classification import MalformedStructuredPayload

    remaining = iter(pending)
    in_flight = {}
    failed = False
    stop_submissions = False
    with ProcessPoolExecutor(
        max_workers=workers, mp_context=multiprocessing.get_context("spawn")
    ) as pool:
        while True:
            while not stop_submissions and len(in_flight) < workers:
                row = next(remaining, None)
                if row is None:
                    break
                in_flight[pool.submit(process_with_retry, row, bff, output)] = row[
                    "accessionNo"
                ]
            if not in_flight:
                break
            done, _ = wait(in_flight, return_when=FIRST_COMPLETED)
            for job in done:
                accession = in_flight.pop(job)
                exc = job.exception()
                if isinstance(exc, MalformedStructuredPayload):
                    print(f"{accession} DEFERRED {exc}", flush=True)
                    failed = True
                elif exc is not None:
                    print(f"{accession} FAILED {exc}", flush=True)
                    failed = stop_submissions = True
                else:
                    report = job.result()
                    print(
                        f"{accession} verified ({report['elapsedSeconds']:.1f}s)",
                        flush=True,
                    )
    return not failed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=DATA,
        help="Pinned manifest and existing light-full/light-pilot-ten directories",
    )
    parser.add_argument("--bff", default="http://127.0.0.1:2980")
    parser.add_argument("--workers", type=int, choices=(1, 2, 3), default=3)
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Publish pending filings and verify the cohort",
    )
    args = parser.parse_args()
    directory = args.data_dir.resolve()
    cohort = load_cohort(directory)
    output = directory / "light-full"
    directories = (output, directory / "light-pilot-ten")

    def plan():
        pending = pending_filings(cohort, directories)
        print(
            f"cohort={len(cohort)} verified={len(cohort) - len(pending)} pending={len(pending)}",
            flush=True,
        )
        return pending

    if not args.execute:
        plan()
        return 0
    output.mkdir(exist_ok=True)
    with (output / "run.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        pending = plan()
        if not pending:
            return 0
        os.environ.update(
            SEC_CLASSIFICATION_PROVIDER="oauth-responses",
            SEC_CLASSIFICATION_MODEL="gpt-6-luna",
            SEC_BENCHMARK_USAGE_DIR=str(output / "telemetry"),
        )
        os.environ.setdefault("SEC_EXTRACTION_BASE_URL", "http://127.0.0.1:2890/v1")
        from domains.sec_modeling.benchmark_usage import benchmark_preflight

        benchmark_preflight()
        if not process_pending(pending, args.bff, output, args.workers):
            return 1
        return int(bool(plan()))


if __name__ == "__main__":
    raise SystemExit(main())
