"""Join actual Canvas capture, retrieval trace and provider ledger by owned thread."""
import argparse
import json
import sqlite3
from collections import defaultdict
from datetime import datetime
from pathlib import Path


def read_lines(path):
    if not path.exists():
        return []
    with path.open() as lines:
        return [json.loads(line) for line in lines if line.strip()]


def time_value(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()


def union_seconds(spans):
    merged = []
    for start, end in sorted(spans):
        if not merged or merged[-1][1] < start:
            merged.append([start, end])
        else:
            merged[-1][1] = max(merged[-1][1], end)
    return sum(end - start for start, end in merged)


def summarize(usage_dir, folder, mode):
    run = folder.parent.name
    scope = f"canvas-{mode}"
    generation = "sec-industry-v1"
    if run.startswith("sec-confirmation-v2-"):
        scope = f"canvas-confirmation-v2-{mode}"
        generation = "sec-industry-v2"
    elif run.startswith("sec-enterprise-"):
        scope = "canvas-enterprise-" + run.removeprefix("sec-enterprise-")
        generation = "sec-industry-v2"
    searches = defaultdict(list)
    calls = defaultdict(list)
    tokens = defaultdict(int)
    for row in read_lines(usage_dir / "canvas-retrieval.jsonl"):
        if row["mode"] == mode and row["generationId"] == generation:
            searches[row["threadId"]].append(row)
    for row in read_lines(usage_dir / f"canvas-{mode}-usage.jsonl"):
        calls[row["threadId"]].append(row)
    unattributed = 0
    trace_windows = [(tid, time_value(s["startedAt"]), time_value(s["endedAt"]))
                     for tid, records in searches.items() for s in records]
    with sqlite3.connect(f"file:{usage_dir}/usage.sqlite3?mode=ro", uri=True) as db:
        rows = db.execute(
            "SELECT created_at,usage_json FROM provider_attempts WHERE scope=? AND purpose='embedding'",
            (scope,),
        )
        for timestamp, usage in rows:
            start = time_value(timestamp + "+00:00")
            owners = {tid for tid, a, b in trace_windows if a < start + 1 and b >= start}
            billed = json.loads(usage or "{}").get("total_tokens", 0)
            if len(owners) == 1:
                tokens[owners.pop()] += billed
            else:
                unattributed += billed

    results = []
    for file in sorted(folder.glob("*/evidence.json")):
        capture = json.loads(file.read_text())
        ids = set(capture.get("ownedThreadIds", []))
        used = [row for tid in ids for row in calls[tid]]
        queries = [row for tid in ids for row in searches[tid]]
        input_tokens = output_tokens = cached = 0
        priced = all(row["model"] == "gpt-6.1-terra" and row["usage"] for row in used)
        for row in used:
            usage = row.get("usage") or {}
            input_tokens += usage.get("input_tokens", 0)
            output_tokens += usage.get("output_tokens", 0)
            cached += (usage.get("input_token_details") or {}).get("cache_read", 0)
        embedding_tokens = sum(tokens[tid] for tid in ids)
        vectors = [(row.get("result") or {}).get("trace", {}).get("queryEmbedding") for row in queries]
        if vectors and all(vectors):
            embedding_tokens = sum(v["requestInputTokens"] for v in vectors)
        citations = file.parent / "citations.json"
        opened = json.loads(citations.read_text()) if citations.exists() else []
        results.append(dict(
            id=capture["id"], browserSeconds=capture["elapsedMs"] / 1000,
            searchSeconds=union_seconds([(time_value(x["startedAt"]), time_value(x["endedAt"])) for x in queries]),
            searchCalls=len(queries), modelCalls=len(used), inputTokens=input_tokens,
            outputTokens=output_tokens, cachedInputTokens=cached, embeddingTokens=embedding_tokens,
            embeddingUsd=embedding_tokens * .02 / 1e6,
            oauthEquivalentUsd=((input_tokens - cached + cached*.05 + output_tokens*5)/1e6
                               if used and priced else None),
            openedCitations=sum(x["status"] == 200 for x in opened),
            completedAnswer=bool(capture["chat"].partition("\n답변\n")[2].strip()),
        ))
    return {"mode": mode, "run": folder.parent.name, "unattributedModeEmbeddingTokens": unattributed,
            "cases": results}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("usage_dir", type=Path)
    parser.add_argument("cases_dir", type=Path)
    parser.add_argument("mode", choices=list("ABC"))
    args = parser.parse_args()
    print(json.dumps(summarize(args.usage_dir, args.cases_dir, args.mode), indent=2))
