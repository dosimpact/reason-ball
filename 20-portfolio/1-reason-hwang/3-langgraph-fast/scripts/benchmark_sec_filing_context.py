"""Compare two SEC synthesis inputs against the same fixed ranked evidence."""

import argparse
import json
from pathlib import Path
from time import monotonic
from urllib.parse import urlsplit

from domains.sec_modeling import lexical_pilot as pilot
from domains.sec_modeling.benchmark_usage import (
    benchmark_preflight,
    metered_client,
    oauth_base,
    usage_enabled,
)
from domains.sec_modeling.classification import oauth_key
from domains.sec_modeling.embedding import embed
from domains.sec_modeling.pilot_filing_context import filing_context, synthesis_rows
from domains.sec_modeling.store import GraphStore
from graph.primary_graphs.research_canvas_agent.tools.research.sec_research import (
    _pilot_model_evidence,
)
from settings import get_settings

GOLD = (
    Path(__file__).resolve().parents[2]
    / "assets/sec-modeling/industry-enterprise-chain-gold.json"
)
GENERATION = "sec-industry-v2"
MODEL = "gpt-6.1-terra"
PROMPT = (
    "Answer the user's SEC research question in their language from only the supplied filing evidence. "
    "Distinguish undirected co-mentions from directed statements with exact quotes. "
    "State what the filings do and do not establish. Prefer decision-relevant findings over search notes. "
    "Identify evidence using issuer, filing date and Item. The UI adds the original links automatically. "
    "Write at most 1,200 characters."
)


def user_question(row):
    return f"{row['prompt']} (제출일 기준 {row['asOf']}, 각 기업의 해당 시점 최신 공시 우선. 공시별 근거를 인용해 줘.)"


def live_summary(client, question, evidence):
    started = monotonic()
    response = client.post(
        oauth_base() + "/responses",
        json={
            "model": MODEL,
            "instructions": PROMPT,
            "store": False,
            "reasoning": {"effort": "low"},
            "input": [
                {
                    "role": "user",
                    "content": json.dumps(
                        {"question": question, "evidence": evidence},
                        ensure_ascii=False,
                    ),
                }
            ],
        },
    )
    result = {"http": response.status_code, "elapsedSeconds": monotonic() - started}
    if not response.is_success:
        return result
    raw = response.json()
    result.update(
        status=raw.get("status"),
        usage=raw.get("usage"),
        answer="\n".join(
            part["text"]
            for item in raw.get("output", [])
            if item["type"] == "message"
            for part in item["content"]
            if part["type"] == "output_text"
        ),
    )
    return result


def build_inputs(store, cases, vectors):
    for case, vector in zip(cases, vectors, strict=True):
        question = user_question(case)
        retrieval = pilot.search(
            store,
            pilot.PilotQuery(
                generationId=GENERATION,
                mode="B",
                query=question,
                asOf=case["asOf"],
                forms=["10-K"],
                topK=10,
            ),
            query_vector=vector,
        )
        rows = _pilot_model_evidence(retrieval, GENERATION, "B")["rows"]
        enhanced = [
            {**row, "filingContext": filing_context(item["text"], row["excerpt"])}
            for row, item in zip(rows, retrieval["items"], strict=True)
        ]
        yield {
            "id": case["id"],
            "question": question,
            "rankedEvidence": retrieval["items"],
            "accessions": [row["filingId"] for row in rows[:8]],
            "control": synthesis_rows(rows),
            "treatment": synthesis_rows(enhanced, use_filing_context=True),
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if not usage_enabled():
        parser.error("Set SEC_BENCHMARK_USAGE_DIR to the shared guarded ledger")
    benchmark_preflight()
    target = urlsplit(get_settings().neo4j_uri)
    if target.hostname not in {"127.0.0.1", "localhost", "::1"} or target.port != 32779:
        parser.error("Use the owned pilot Neo4j on loopback port 32779")
    cases = json.loads(GOLD.read_text())
    if len(cases) != 15 or len({case["id"] for case in cases}) != 15:
        parser.error("Expected the frozen 15-case enterprise synthesis set")
    args.output.mkdir(parents=True, exist_ok=True)
    inputs_path = args.output / "matched-inputs.json"
    if inputs_path.exists():
        inputs = json.loads(inputs_path.read_text())
    else:
        vectors = embed([user_question(case) for case in cases])
        store = GraphStore()
        try:
            inputs = list(build_inputs(store, cases, vectors))
        finally:
            store.close()
        staged = inputs_path.with_suffix(".tmp")
        staged.write_text(json.dumps(inputs, ensure_ascii=False) + "\n")
        staged.replace(inputs_path)
    output = args.output / "answers.jsonl"
    completed = (
        {
            (row["id"], row["arm"])
            for row in (json.loads(line) for line in output.read_text().splitlines())
        }
        if output.exists()
        else set()
    )
    with (
        metered_client(
            "sec_enterprise_synthesis",
            timeout=90,
            follow_redirects=False,
            trust_env=False,
            headers={"Authorization": "Bearer " + oauth_key()},
        ) as client,
        output.open("a") as sink,
    ):
        for index, case in enumerate(inputs):
            # Counterbalance request order. Prompts, passages and graph are otherwise fixed.
            for arm in (
                ("control", "treatment") if index % 2 == 0 else ("treatment", "control")
            ):
                if (case["id"], arm) in completed:
                    continue
                summary = live_summary(client, case["question"], case[arm])
                sink.write(
                    json.dumps(
                        {"id": case["id"], "arm": arm, **summary}, ensure_ascii=False
                    )
                    + "\n"
                )
                sink.flush()
                if summary["http"] not in {200}:
                    raise RuntimeError(
                        f"SEC OAuth synthesis stopped on HTTP {summary['http']}"
                    )


if __name__ == "__main__":
    main()
