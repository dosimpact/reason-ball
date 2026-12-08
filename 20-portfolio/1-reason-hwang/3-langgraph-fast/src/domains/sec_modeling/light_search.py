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
    for filing, chunk_ids in by_filing.items():
        for fact in light_facts_for_chunks(store, filing, chunk_ids):
            if fact["generationId"] == publications[filing]:
                by_chunk[fact["chunkId"]].append(fact)
    for chunk in result["items"]:
        chunk["facts"] = by_chunk[chunk["id"]]
    return {**result, "profile": LIGHT_PROFILE}
