"""Add local Gemma vectors to active Model 2 rows while preserving evidence IDs."""

import argparse
import json

from domains.sec_modeling.embedding import (
    DIMENSIONS,
    INPUT_VERSION,
    MODEL,
    embedding_cache_key,
)
from domains.sec_modeling.store import GraphStore
from domains.sec_modeling.vector import document_vectors

BATCH_SIZE = 64


def backfill(store, filing_ids):
    generations = store.query(
        """MATCH (:SecPublication)-[:ACTIVE]->(g:SecGeneration {stage:2})
        WHERE $allActive OR g.filingId IN $filings
        RETURN DISTINCT g.id AS id ORDER BY id""",
        allActive=not filing_ids,
        filings=filing_ids,
    )
    updated = {}
    for generation in generations:
        identity = generation["id"]
        updated[identity] = 0
        while True:
            missing = store.query(
                """MATCH (v:SecVector {generationId:$generation})
                WHERE v.kind IN ['chunk','statement'] AND
                  NOT coalesce(v.gemmaInputVersion=$version AND size(v.gemmaEmbedding)=$dimensions,false)
                RETURN v.id AS id,v.text AS text ORDER BY v.id LIMIT $limit""",
                generation=identity,
                version=INPUT_VERSION,
                dimensions=DIMENSIONS,
                limit=BATCH_SIZE,
            )
            if not missing:
                break
            keyed_texts = {
                embedding_cache_key(row["text"]): row["text"] for row in missing
            }
            vectors = document_vectors(store, keyed_texts)
            result = store.query(
                """UNWIND $rows AS row MATCH (v:SecVector {id:row.id,generationId:$generation})
                SET v.gemmaCacheKey=row.key,v.gemmaEmbedding=row.vector,v.gemmaModel=$model,
                    v.gemmaInputVersion=$version,v.gemmaDimensions=$dimensions
                RETURN count(v) AS updated""",
                rows=[
                    {"id": row["id"], "key": key, "vector": vectors[key]}
                    for row in missing
                    for key in (embedding_cache_key(row["text"]),)
                ],
                generation=identity,
                model=MODEL,
                version=INPUT_VERSION,
                dimensions=DIMENSIONS,
            )
            updated[identity] += result[0]["updated"]
    return updated


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    scope = parser.add_mutually_exclusive_group(required=True)
    scope.add_argument("--filing-id", action="append", default=[])
    scope.add_argument("--all-active", action="store_true")
    args = parser.parse_args()
    store = GraphStore()
    try:
        store.initialize(allow_migration=True)
        print(json.dumps(backfill(store, args.filing_id)))
    finally:
        store.close()


if __name__ == "__main__":
    main()
