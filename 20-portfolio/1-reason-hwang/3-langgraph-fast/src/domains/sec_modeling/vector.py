"""GraphRAG Toolkit VectorIndex adapter backed by native Neo4j vectors."""

import json
import os
from typing import Any

from graphrag_toolkit.lexical_graph.storage.vector.vector_index import VectorIndex
from pydantic import PrivateAttr

from domains.sec_modeling.embedding import (
    DIMENSIONS,
    INPUT_VERSION,
    MODEL,
    embed,
    embed_queries,
    embedding_cache_key,
    valid_vector,
)
from domains.sec_modeling.store import GraphStore


def document_vectors(store, keyed_texts):
    """Reuse vectors from the same model and input contract before embedding misses."""
    contract = {"model": MODEL, "version": INPUT_VERSION, "dimensions": DIMENSIONS}
    cached = store.query(
        """UNWIND $keys AS key
        CALL (key) {
            MATCH (v:SecVector {gemmaCacheKey:key})
            WHERE v.gemmaModel=$model AND v.gemmaInputVersion=$version
            AND size(v.gemmaEmbedding)=$dimensions
            RETURN v.gemmaEmbedding AS vector LIMIT 1
        }
        RETURN key, vector""",
        keys=list(keyed_texts),
        **contract,
    )
    vectors = {}
    invalid_keys = []
    for row in cached:
        if valid_vector(row["vector"]):
            vectors[row["key"]] = row["vector"]
        else:
            invalid_keys.append(row["key"])
    if invalid_keys:
        # An invalid first hit can coexist with a valid copy in another generation.
        alternates = store.query(
            """MATCH (v:SecVector) WHERE v.gemmaCacheKey IN $keys AND v.gemmaModel=$model
            AND v.gemmaInputVersion=$version AND size(v.gemmaEmbedding)=$dimensions
            RETURN v.gemmaCacheKey AS key,v.gemmaEmbedding AS vector""",
            keys=invalid_keys,
            **contract,
        )
        vectors.update(
            (row["key"], row["vector"])
            for row in alternates
            if valid_vector(row["vector"])
        )
    missing = {key: text for key, text in keyed_texts.items() if key not in vectors}
    if missing:
        vectors.update(zip(missing, embed(list(missing.values())), strict=True))
    return vectors


def save_document_vectors(store, generation_id, filing_id, kind, nodes):
    if not nodes:
        return
    texts = [n.get_content() for n in nodes]
    keys = [embedding_cache_key(text) for text in texts]
    cache = document_vectors(store, dict(zip(keys, texts, strict=True)))
    vectors = [cache[key] for key in keys]
    rows = []
    for node, text, vector, cache_key in zip(nodes, texts, vectors, keys, strict=True):
        rows.append(
            {
                "id": f"{generation_id}:{kind}:{node.node_id}",
                "toolkitId": node.node_id,
                "generationId": generation_id,
                "filingId": filing_id,
                "kind": kind,
                "chunkId": node.metadata.get(
                    "chunk", node.metadata.get("statement", {})
                ).get("chunkId", ""),
                "text": text,
                "metadata": json.dumps(node.metadata),
                "gemmaEmbedding": vector,
                "gemmaCacheKey": cache_key,
                "gemmaModel": MODEL,
                "gemmaDimensions": DIMENSIONS,
                "gemmaInputVersion": INPUT_VERSION,
            }
        )
    if os.getenv("SEC_MODELING_COMPACT_VECTOR_WRITES") == "1":
        compact_rows = []
        for row in rows:
            vector = row.pop("gemmaEmbedding")
            compact_rows.append({"properties": row, "vector": vector})
        store.query(
            """UNWIND $rows AS row
            MERGE (n:SecVector {id:row.properties.id}) SET n += row.properties
            WITH n, row
            CALL db.create.setNodeVectorProperty(n, 'gemmaEmbedding', row.vector)""",
            rows=compact_rows,
        )
        return
    store.query(
        "UNWIND $rows AS row MERGE (n:SecVector {id:row.id}) SET n += row",
        rows=rows,
    )


class Neo4jVectorIndex(VectorIndex):
    generation_id: str
    filing_id: str
    _store: Any = PrivateAttr(default=None)

    @property
    def store(self):
        if self._store is None:
            self._store = GraphStore()
        return self._store

    def add_embeddings(self, nodes):
        if nodes:
            save_document_vectors(
                self.store, self.generation_id, self.filing_id, self.index_name, nodes
            )
        return nodes

    def top_k(self, query_bundle, top_k=5, filter_config=None):
        if filter_config is not None:
            raise ValueError("Use SEC scoped search for metadata filtering")
        vector = query_bundle.embedding
        if not valid_vector(vector):
            vector = embed_queries([query_bundle.query_str])[0]
        return self.store.query(
            "MATCH (n:SecVector {generationId:$g,kind:$kind}) WHERE n.gemmaInputVersion=$version AND size(n.gemmaEmbedding)=$dimensions RETURN n.toolkitId AS id, n.text AS text, vector.similarity.cosine(n.gemmaEmbedding,$v) AS score ORDER BY score DESC LIMIT $k",
            g=self.generation_id,
            kind=self.index_name,
            v=vector,
            version=INPUT_VERSION,
            dimensions=DIMENSIONS,
            k=top_k,
        )

    def get_embeddings(self, ids=None):
        return self.store.query(
            "MATCH (n:SecVector {generationId:$g,kind:$kind}) WHERE n.toolkitId IN $ids AND n.gemmaInputVersion=$version AND size(n.gemmaEmbedding)=$dimensions RETURN n.toolkitId AS id,n.gemmaEmbedding AS embedding,n.text AS text",
            g=self.generation_id,
            kind=self.index_name,
            ids=ids or [],
            version=INPUT_VERSION,
            dimensions=DIMENSIONS,
        )

    def update_versioning(self, versioning_timestamp, ids=None):
        self.store.query(
            "MATCH (n:SecVector {generationId:$g}) WHERE n.toolkitId IN $ids SET n.versionTimestamp=$t",
            g=self.generation_id,
            ids=ids or [],
            t=versioning_timestamp,
        )
        return ids or []

    def enable_for_versioning(self, ids=None):
        return self.update_versioning(0, ids)

    def delete_embeddings(self, ids=None):
        self.store.query(
            "MATCH (n:SecVector {generationId:$g,kind:$kind}) WHERE n.toolkitId IN $ids DELETE n",
            g=self.generation_id,
            kind=self.index_name,
            ids=ids or [],
        )

    def close(self):
        if self._store:
            self._store.close()
