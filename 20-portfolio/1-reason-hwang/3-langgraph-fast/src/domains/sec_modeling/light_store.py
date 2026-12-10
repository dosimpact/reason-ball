"""Publish lightweight lexical and XBRL generations under their Model 1 source."""

import hashlib
import json

from domains.sec_modeling.light_extraction import PROFILE as LIGHT_PROFILE
from domains.sec_modeling.model2_policy import TOPICS

# Traversing from the indexed Model 1 publication isolates profiles and avoids a
# whole-graph scan. An input replacement immediately hides the old generation.
_ACTIVE = """
MATCH (p:SecPublication {id:$source})-[:ACTIVE]->(base:SecGeneration {stage:1})
MATCH (p)-[:LIGHT_PROFILE]->(slot:SecLightPublication {profile:$profile,stage:$stage})
MATCH (slot)-[:LIGHT_ACTIVE]->(g:SecLightGeneration)-[:USES_SOURCE]->(base)
WHERE base.sourceHash=g.sourceHash AND base.filingId=$filing
"""


def _scope(filing_id, stage, profile):
    if stage not in (2, 3) or not filing_id or not profile:
        raise ValueError("Expected a filing and a stage 2 or 3 lightweight profile")
    return {
        "source": f"{filing_id}:1",
        "filing": filing_id,
        "stage": stage,
        "profile": profile,
    }


def active_light(store, filing_id, stage, profile=LIGHT_PROFILE):
    rows = store.query(
        _ACTIVE + " RETURN properties(g) AS g", **_scope(filing_id, stage, profile)
    )
    return rows[0]["g"] if rows else None


def _lexical_rows(records):
    rows = []
    for n, fact in enumerate(records):
        fields = {
            key: fact[key]
            for key in ("subject", "predicate", "object", "objectKind", "topic")
        }
        if not all(
            isinstance(value, str) and value.strip() for value in fields.values()
        ):
            raise ValueError("Empty lexical fact field")
        if fields["topic"] not in TOPICS or fields["objectKind"] not in (
            "entity",
            "value",
        ):
            raise ValueError("Unknown lightweight topic or object kind")
        evidence = fact["evidence"]
        if not evidence:
            raise ValueError("Lexical fact has no source")
        for ref in evidence:
            if (
                not isinstance(ref["quote"], str)
                or not ref["quote"].strip()
                or type(ref["start"]) is not int
                or type(ref["end"]) is not int
                or ref["start"] < 0
                or ref["end"] - ref["start"] != len(ref["quote"])
            ):
                raise ValueError("Invalid evidence span")
        rows.append(
            dict(
                **fields,
                n=n,
                subjectKey=fields["subject"].casefold(),
                objectKey=fields["object"].casefold(),
                evidence=evidence,
            )
        )
    return rows


_WRITE_FACTS = """
MATCH (p:SecPublication {id:$source})-[:LIGHT_PROFILE]->(slot:SecLightPublication {profile:$profile,stage:$stage})
MATCH (slot)-[:HAS_GENERATION]->(g:SecLightGeneration {id:$id})
UNWIND $rows AS row
CREATE (g)-[:HAS_FACT]->(f:SecLightFact {id:g.id+':'+toString(row.n),
    subject:row.subject,predicate:row.predicate,object:row.object,objectKind:row.objectKind})
MERGE (g)-[:HAS_TOPIC]->(t:SecLightTopic {name:row.topic})
CREATE (f)-[:HAS_TOPIC]->(t)
MERGE (g)-[:HAS_ENTITY]->(s:SecLightEntity {key:row.subjectKey}) ON CREATE SET s.name=row.subject
CREATE (f)-[:SUBJECT]->(s)
FOREACH (_ IN CASE WHEN row.objectKind='entity' THEN [1] ELSE [] END |
    MERGE (g)-[:HAS_ENTITY]->(o:SecLightEntity {key:row.objectKey}) ON CREATE SET o.name=row.object
    CREATE (f)-[:OBJECT]->(o))
WITH f,row UNWIND row.evidence AS ref
MATCH (v:SecVector {id:ref.chunkId,kind:'chunk',generationId:$input,filingId:$filing})
MATCH (:Filing {id:$filing})-[:HAS_ITEM]->(i:Item {id:ref.itemId,generationId:$input,filingId:$filing})
WHERE substring(v.text,ref.start,ref.end-ref.start)=ref.quote
CREATE (f)-[:EVIDENCED_BY {start:ref.start,end:ref.end,itemId:i.id}]->(v)
RETURN i.id AS itemId,v.metadata AS metadata
"""


def _write_records(tx, params, records, stage):
    if stage == 3:
        tx.run(
            """
            MATCH (p:SecPublication {id:$source})-[:LIGHT_PROFILE]->(slot:SecLightPublication {profile:$profile,stage:$stage})
            MATCH (slot)-[:HAS_GENERATION]->(g:SecLightGeneration {id:$id})
            UNWIND $rows AS row CREATE (g)-[:HAS_METRIC]->(:SecLightMetric {ordinal:row.n,data:row.data})
            """,
            **params,
            rows=[
                {"n": i, "data": json.dumps(r, ensure_ascii=False)}
                for i, r in enumerate(records)
            ],
        ).consume()
        return
    rows = _lexical_rows(records)
    references = tx.run(_WRITE_FACTS, **params, rows=rows).data()
    if len(references) != sum(len(r["evidence"]) for r in rows):
        raise ValueError("Missing Model 1 item/chunk or source quote mismatch")
    for ref in references:
        metadata = json.loads(ref["metadata"])
        item_id = metadata.get("itemId") or metadata.get("source", {}).get(
            "metadata", {}
        ).get("itemId")
        if item_id != ref["itemId"]:
            raise ValueError("Model 1 chunk belongs to a different item")


def _lock_source(tx, params):
    # Legacy GraphStore.publish takes this same write lock before moving ACTIVE.
    row = tx.run(
        """MATCH (p:SecPublication {id:$source})
        SET p.lock=coalesce(p.lock,0)+1
        WITH p MATCH (p)-[:ACTIVE]->(base:SecGeneration {stage:1,filingId:$filing})
        RETURN base.id AS id,base.sourceHash AS hash""",
        **params,
    ).single()
    if not row:
        raise ValueError("Model 1 source unavailable")
    return row


def publish_light(
    store,
    *,
    filing_id,
    stage,
    source_hash,
    input_generation_id,
    records,
    profile=LIGHT_PROFILE,
):
    """Atomically publish once per profile and source. Retries reuse the winner."""
    params = dict(
        **_scope(filing_id, stage, profile), input=input_generation_id, hash=source_hash
    )
    generation = hashlib.sha256(json.dumps(params, sort_keys=True).encode()).hexdigest()
    params["id"] = generation

    def publish(tx):
        source = _lock_source(tx, params)
        if source["id"] != input_generation_id or source["hash"] != source_hash:
            raise ValueError("Model 1 changed before lightweight publication")
        slot = tx.run(
            """
            MATCH (p:SecPublication {id:$source})
            MERGE (p)-[:LIGHT_PROFILE]->(s:SecLightPublication {profile:$profile,stage:$stage})
            WITH s
            OPTIONAL MATCH (s)-[:LIGHT_ACTIVE]->(current:SecLightGeneration)
            OPTIONAL MATCH (s)-[:HAS_GENERATION]->(stored:SecLightGeneration {id:$id})
            RETURN current.id AS current,stored.id AS stored""",
            **params,
        ).single()
        if slot["current"] == generation:
            return generation
        if not slot["stored"]:
            tx.run(
                """
                MATCH (p:SecPublication {id:$source})-[:ACTIVE]->(base:SecGeneration {id:$input})
                MATCH (p)-[:LIGHT_PROFILE]->(s:SecLightPublication {profile:$profile,stage:$stage})
                CREATE (s)-[:HAS_GENERATION]->(g:SecLightGeneration {id:$id,profile:$profile,stage:$stage,
                    inputGenerationId:$input,filingId:$filing,sourceHash:$hash,recordCount:$count})
                CREATE (g)-[:USES_SOURCE]->(base)""",
                **params,
                count=len(records),
            ).consume()
            _write_records(tx, params, records, stage)
        tx.run(
            """
            MATCH (p:SecPublication {id:$source})-[:LIGHT_PROFILE]->(s:SecLightPublication {profile:$profile,stage:$stage})
            MATCH (s)-[:HAS_GENERATION]->(g:SecLightGeneration {id:$id})
            OPTIONAL MATCH (s)-[old:LIGHT_ACTIVE]->(prev:SecLightGeneration)
            SET s.history=coalesce(s.history,[])+CASE WHEN prev IS NULL THEN [] ELSE [prev.id] END
            DELETE old CREATE (s)-[:LIGHT_ACTIVE]->(g)""",
            **params,
        ).consume()
        return generation

    with store.driver.session(database=store.database) as session:
        return session.execute_write(publish)


def rollback_light(
    store, filing_id, stage, expected_generation_id, profile=LIGHT_PROFILE
):
    """Compare-and-swap the lightweight slot back one publication, including to empty."""
    params = dict(**_scope(filing_id, stage, profile), expected=expected_generation_id)

    def rollback(tx):
        _lock_source(tx, params)
        row = tx.run(
            """
            MATCH (p:SecPublication {id:$source})-[:LIGHT_PROFILE]->(s:SecLightPublication {profile:$profile,stage:$stage})
            MATCH (s)-[old:LIGHT_ACTIVE]->(:SecLightGeneration {id:$expected})
            OPTIONAL MATCH (s)-[:HAS_GENERATION]->(prev:SecLightGeneration) WHERE prev.id=last(s.history)
            DELETE old SET s.history=s.history[..-1]
            FOREACH (_ IN CASE WHEN prev IS NULL THEN [] ELSE [1] END | CREATE (s)-[:LIGHT_ACTIVE]->(prev))
            RETURN prev.id AS previous""",
            **params,
        ).single()
        if not row:
            raise ValueError("Lightweight publication changed before rollback")
        return row["previous"]

    with store.driver.session(database=store.database) as session:
        return session.execute_write(rollback)


def light_facts_for_chunks(
    store, filing_id, chunk_ids, profile=LIGHT_PROFILE, *, expected_generation=None
):
    """Return None if the expected publication no longer supplies these chunks."""
    if not chunk_ids:
        return []
    rows = store.query(
        _ACTIVE
        + """
        AND ($expected IS NULL OR g.id=$expected)
        MATCH (filing:Filing {id:$filing})
        OPTIONAL MATCH (g)-[:HAS_FACT]->(fact:SecLightFact)-[ref:EVIDENCED_BY]->(v:SecVector),
            (fact)-[:HAS_TOPIC]->(t:SecLightTopic)
        WHERE v.id IN $chunks AND v.generationId=base.id
        RETURN g.id AS generationId,fact.id AS factId,fact.subject AS subject,fact.predicate AS predicate,
            fact.object AS object,fact.objectKind AS objectKind,t.name AS topic,v.id AS chunkId,
            ref.itemId AS itemId,ref.start AS start,ref.end AS end,
            substring(v.text,ref.start,ref.end-ref.start) AS quote,filing.sourceUrl AS sourceUrl
        ORDER BY chunkId,start,factId""",
        **_scope(filing_id, 2, profile),
        chunks=list(chunk_ids),
        expected=expected_generation,
    )
    if expected_generation is not None and not rows:
        return None
    return [row for row in rows if row["factId"] is not None]


def light_xbrl_facts(store, filing_id, profile=LIGHT_PROFILE, *, offset=0, limit=None):
    if offset < 0 or (limit is not None and limit < 0):
        raise ValueError("Invalid lightweight metric pagination")
    rows = store.query(
        _ACTIVE
        + """
        MATCH (g)-[:HAS_METRIC]->(metric:SecLightMetric)
        RETURN metric.data AS data ORDER BY metric.ordinal SKIP $offset"""
        + ("" if limit is None else " LIMIT $limit"),
        **_scope(filing_id, 3, profile),
        offset=offset,
        limit=limit,
    )
    return [json.loads(row["data"]) for row in rows]
