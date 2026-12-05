"""Opt-in generation-local Neo4j indexes with a bounded dated rescue."""

import json
import re
from hashlib import sha256
from time import monotonic

from domains.sec_modeling.embedding import DIMENSIONS, INPUT_VERSION

INDEX_POLICY = "generation-ann/2"
ANN_CAP = 480
RESCUE_CAP = 640


def _names(generation):
    tag = sha256(generation.encode()).hexdigest()[:20]
    return f"SecPilotSearch_{tag}", f"sec_pilot_keyword_{tag}", f"sec_pilot_vector_{tag}"


def create_indexes(store, generation):
    label, keyword_index, vector_index = _names(generation)
    store.query(
        f"""MATCH (:SecRecord {{id:$generation}})-[:PILOT_CONTAINS]->
          (chunk:SecPilotChunk)-[:PILOT_VECTOR]->(v)
        WHERE v.gemmaInputVersion=$version AND size(v.gemmaEmbedding)=$dimensions
        MERGE (candidate:{label} {{chunkId:chunk.id}})
        SET candidate.generationId=$generation,candidate.filingDate=chunk.filingDate,
          candidate.form=chunk.form,candidate.text=v.text,candidate.embedding=v.gemmaEmbedding""",
        generation=generation, version=INPUT_VERSION, dimensions=DIMENSIONS,
    )
    store.query(f"CREATE FULLTEXT INDEX {keyword_index} IF NOT EXISTS FOR (candidate:{label}) ON EACH [candidate.text]")
    store.query(
        f"""CREATE VECTOR INDEX {vector_index} IF NOT EXISTS FOR (candidate:{label}) ON candidate.embedding
        OPTIONS {{indexConfig: {{`vector.dimensions`: {DIMENSIONS}, `vector.similarity_function`: 'cosine'}}}}"""
    )
    names = [keyword_index, vector_index]
    for name in names:
        store.query("CALL db.awaitIndex($name, 120)", name=name)
    return store.query(
        "SHOW INDEXES YIELD name,type,state,populationPercent WHERE name IN $names RETURN name,type,state,populationPercent",
        names=names,
    )


def _lucene_query(terms):
    phrases = [term.strip() for term in terms if re.fullmatch(r"[^\W_]+(?:[ -][^\W_]+)*", term.strip())]
    return " OR ".join(f'"{term}"' for term in phrases)


_SCOPED_RESULT = """
WITH node,score
WHERE node.generationId=$generation AND node.filingDate <= $asOf
    AND (size($forms)=0 OR node.form IN $forms)
MATCH (chunk:SecRecord {id:node.chunkId})
WHERE chunk:SecPilotChunk AND chunk.generationId=$generation
    AND chunk.filingDate <= $asOf AND (size($forms)=0 OR chunk.form IN $forms)
    AND EXISTS { MATCH (:SecRecord {id:$generation})-[:PILOT_CONTAINS]->(chunk) }
RETURN chunk.data AS data,node.text AS text,score
ORDER BY score DESC,chunk.id LIMIT $limit
"""
_INDEX_CALLS = {
    "keyword": "CALL db.index.fulltext.queryNodes($index,$lucene,{limit:$candidates}) YIELD node,score",
    "vector": "CALL db.index.vector.queryNodes($index,$candidates,$vector) YIELD node,score",
}
_RESCUE = """
MATCH (:SecRecord {id:$generation})-[:PILOT_CONTAINS]->(chunk:SecPilotChunk)-[:PILOT_VECTOR]->(v)
WHERE chunk.generationId=$generation AND chunk.filingDate <= $asOf
  AND (size($forms)=0 OR chunk.form IN $forms)
WITH chunk,v ORDER BY chunk.filingDate DESC,chunk.id LIMIT $rescueCap
"""


def indexed_candidates(store, generation, request, terms, vector, limit):
    _, keyword_index, vector_index = _names(generation)
    params = {
        "generation": generation, "asOf": request.asOf.isoformat(), "forms": request.forms,
        "limit": limit, "candidates": min(ANN_CAP, limit * 4), "lucene": _lucene_query(terms),
        "terms": terms, "vector": vector, "rescueCap": RESCUE_CAP,
    }
    result = {}
    trace = {}
    for kind, index, score in (
        ("keyword", keyword_index, "size([term IN $terms WHERE toLower(v.text) CONTAINS term])"),
        ("vector", vector_index, "vector.similarity.cosine(v.gemmaEmbedding,$vector)"),
    ):
        started = monotonic()
        rows = [] if kind == "keyword" and not params["lucene"] else store.query(
            _INDEX_CALLS[kind] + _SCOPED_RESULT, **params, index=index,
        )
        returned = len(rows)
        rescued = 0
        if returned < limit and (kind == "vector" or params["lucene"]):
            candidates = store.query(
                _RESCUE + f" WITH chunk,v,{score} AS score WHERE score > 0"
                " RETURN chunk.data AS data,v.text AS text,score ORDER BY score DESC,chunk.id LIMIT $limit",
                **params,
            )
            known = {json.loads(row["data"])["id"] for row in rows}
            additional = [row for row in candidates if json.loads(row["data"])["id"] not in known]
            rescued = min(len(additional), limit - returned)
            rows.extend(additional[:rescued])
        result[kind] = rows
        trace[kind] = {
            "index": index, "indexCandidatesMax": params["candidates"], "indexReturned": returned,
            "rescueScopeMax": RESCUE_CAP, "rescueReturned": rescued,
            "elapsedMs": round((monotonic() - started) * 1000, 2),
        }
    return result, trace
