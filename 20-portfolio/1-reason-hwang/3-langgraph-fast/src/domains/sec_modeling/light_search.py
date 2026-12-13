"""Search the Model 1 inputs of active lightweight publications."""

from collections import defaultdict

from domains.sec_modeling.light_store import (
    LIGHT_PROFILE,
    active_light,
    light_facts_for_chunks,
)
from domains.sec_modeling.search import search_generations


def search_light(request, store):
    publications = {}
    generations = []
    chunk_count = 0
    for filing in dict.fromkeys(request.filingIds):
        publication = active_light(store, filing, 2)
        if not publication:
            continue
        source = store.active(filing, 1)
        if not source or source["id"] != publication["inputGenerationId"]:
            continue
        publications[filing] = publication["id"]
        generations.append(source["id"])
        chunk_count += source["searchableChunks"]
    result = search_generations(request, store, generations, chunk_count, False)
    by_filing = defaultdict(list)
    for chunk in result["items"]:
        by_filing[chunk["filingId"]].append(chunk["id"])
    by_chunk = defaultdict(list)
    visible = set()
    for filing, chunk_ids in by_filing.items():
        facts = light_facts_for_chunks(
            store, filing, chunk_ids, expected_generation=publications[filing]
        )
        if facts is None:
            continue
        visible.add(filing)
        for fact in facts:
            by_chunk[fact["chunkId"]].append(fact)
    items = [chunk for chunk in result["items"] if chunk["filingId"] in visible]
    for chunk in items:
        chunk["facts"] = by_chunk[chunk["id"]]
    return {**result, "items": items, "total": len(items), "profile": LIGHT_PROFILE}
