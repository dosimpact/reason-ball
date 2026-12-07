"""Immutable generations; publication is the only mutable visibility pointer."""

import json
import uuid

from neo4j import GraphDatabase

from domains.sec_modeling.embedding import CACHE_INDEX, DIMENSIONS, VECTOR_INDEX
from domains.sec_modeling.item_storage import item_record
from settings import AppSettings, get_settings

CONSTRAINED_LABELS = ("SecGeneration", "SecRecord", "SecPublication", "SecRun", "SecVector")
GENERATION_INDEXES = ("sec_record_generation", "sec_vector_generation")


class RunAlreadyExecuting(RuntimeError):
    pass


class ModelingSchemaNotReady(ValueError):
    pass


class GraphStore:
    def __init__(
        self, settings: AppSettings | None = None, database: str | None = None
    ):
        s = settings or get_settings()
        self.profile = s.env_profile
        self.driver = GraphDatabase.driver(
            s.neo4j_uri,
            auth=(s.neo4j_user, s.neo4j_password),
            # Model extraction can leave a pooled socket idle between Item writes.
            liveness_check_timeout=30,
        )
        self.database = database or s.neo4j_database

    def close(self):
        self.driver.close()

    def query(self, cypher, **params):
        with self.driver.session(database=self.database) as session:
            return session.run(cypher, **params).data()

    def initialize(self, *, allow_migration: bool = False):
        if not allow_migration:
            try:
                self.validate_constraints()
                self.validate_indexes()
            except ModelingSchemaNotReady:
                if self.profile not in (None, "local"):
                    raise
            else:
                return
        for label in CONSTRAINED_LABELS:
            self.query(
                f"CREATE CONSTRAINT {label.lower()}_id IF NOT EXISTS FOR (n:{label}) REQUIRE n.id IS UNIQUE"
            )
        self.query(
            "CREATE INDEX sec_record_generation IF NOT EXISTS FOR (n:SecRecord) ON (n.generationId)"
        )
        self.query(
            f"CREATE INDEX {CACHE_INDEX} IF NOT EXISTS FOR (n:SecVector) ON (n.gemmaCacheKey)"
        )
        self.query(
            f"""CREATE VECTOR INDEX {VECTOR_INDEX} IF NOT EXISTS FOR (n:SecVector) ON n.gemmaEmbedding
            OPTIONS {{indexConfig: {{`vector.dimensions`: {DIMENSIONS}, `vector.similarity_function`: 'cosine'}}}}"""
        )

        self.query(
            "CREATE INDEX sec_vector_generation IF NOT EXISTS FOR (n:SecVector) ON (n.generationId)"
        )

        for name in (VECTOR_INDEX, CACHE_INDEX, *GENERATION_INDEXES):
            self.query("CALL db.awaitIndex($name, 30)", name=name)
        self.validate_constraints()
        self.validate_indexes()

    def validate_constraints(self):
        names = {row["name"] for row in self.query("SHOW CONSTRAINTS YIELD name RETURN name")}
        required = {f"{label.lower()}_id" for label in CONSTRAINED_LABELS}
        if not required.issubset(names):
            raise ModelingSchemaNotReady(
                "SEC modeling schema migration required; DDL is local-only"
            )

    def validate_indexes(self):
        rows = self.query(
            "SHOW INDEXES YIELD name,type,state,options WHERE name IN $names RETURN name,type,state,options",
            names=[VECTOR_INDEX, CACHE_INDEX, *GENERATION_INDEXES],
        )
        indexes = {row["name"]: row for row in rows}
        vector = indexes.get(VECTOR_INDEX, {})
        config = vector.get("options", {}).get("indexConfig", {})
        if (
            vector.get("type") != "VECTOR"
            or vector.get("state") != "ONLINE"
            or config.get("vector.dimensions") != DIMENSIONS
            or str(config.get("vector.similarity_function", "")).lower() != "cosine"
        ):
            raise ModelingSchemaNotReady(
                f"SEC vector index must be ONLINE with {DIMENSIONS} dimensions and cosine; explicit schema migration required"
            )
        if indexes.get(CACHE_INDEX, {}).get("state") != "ONLINE":
            raise ModelingSchemaNotReady("SEC embedding cache index is missing or offline")
        if any(indexes.get(name, {}).get("state") != "ONLINE" for name in GENERATION_INDEXES):
            raise ModelingSchemaNotReady("SEC generation indexes are missing or offline")

    def run_state(self, run_id):
        rows = self.query("MATCH (r:SecRun {id:$id}) RETURN r", id=run_id)
        if not rows:
            return {"status": "UNKNOWN"}
        state = dict(rows[0]["r"])
        if "counts" in state:
            state["counts"] = json.loads(state["counts"])
        return state

    def set_run(self, run_id, **props):
        props = {
            k: json.dumps(v) if isinstance(v, dict) else v for k, v in props.items()
        }
        self.query("MERGE (r:SecRun {id:$id}) SET r += $props", id=run_id, props=props)

    def claim(self, run_id, token):
        nonce = uuid.uuid4().hex
        rows = self.query(
            "MERGE (r:SecRun {id:$id}) ON CREATE SET r.executionToken=$token,r.status='RUNNING',r.claimNonce=$nonce SET r.lock=coalesce(r.lock,0)+1 RETURN r.executionToken AS token,r.status AS status,r.claimNonce AS nonce",
            id=run_id,
            token=token,
            nonce=nonce,
        )
        state = rows[0]
        if state["token"] != token or state["status"] not in ("RUNNING", "SUCCEEDED"):
            raise InterruptedError("Execution token is fenced or cancelled")
        if state["status"] == "RUNNING" and state["nonce"] != nonce:
            raise RunAlreadyExecuting(
                "Run is already executing; reconcile or cancel before retry"
            )
        return state["status"]

    def cancel(self, run_id, token):
        rows = self.query(
            "MERGE (r:SecRun {id:$id}) ON CREATE SET r.executionToken=$token,r.status='CANCELLED' SET r.lock=coalesce(r.lock,0)+1 WITH r WHERE r.executionToken=$token AND r.status='RUNNING' SET r.status='CANCELLED' RETURN r.status AS status",
            id=run_id,
            token=token,
        )
        return rows

    def finish_failed(self, run_id, token, status, code):
        self.query(
            "MATCH (r:SecRun {id:$id}) WHERE r.executionToken=$token AND r.status='RUNNING' SET r.status=$status,r.errorCode=$code",
            id=run_id,
            token=token,
            status=status,
            code=code,
        )

    def active(self, filing_id, stage):
        rows = self.query(
            "MATCH (p:SecPublication {id:$id})-[:ACTIVE]->(g:SecGeneration) RETURN g",
            id=f"{filing_id}:{stage}",
        )
        return dict(rows[0]["g"]) if rows else None

    def publication_summaries(self):
        """Return only active publication metadata for cross-store readiness filtering."""
        rows = self.query(
            "MATCH (p:SecPublication)-[:ACTIVE]->(g:SecGeneration) "
            "RETURN p.id AS publicationId,g.id AS generationId,g.sourceHash AS sourceHash,"
            "g.inputGenerationId AS inputGenerationId"
        )
        result = {}
        for row in rows:
            parts = str(row["publicationId"]).split(":")
            if len(parts) != 4:
                continue
            prefix, cik, accession, stage = parts
            if prefix != "filing" or stage not in ("1", "2", "3"):
                continue
            identity = (cik, accession)
            item = result.setdefault(identity, {"cik": cik, "accessionNo": accession, "stages": {}})
            item["stages"][stage] = {key: row[key] for key in ("generationId", "sourceHash", "inputGenerationId")}
        return list(result.values())

    def active_many(self, filings):
        """Read page publications in one indexed query; never scan all generations."""
        identities = [f"filing:{f['cik']}:{f['accessionNo']}" for f in filings]
        publications = [f"{identity}:{stage}" for identity in identities for stage in (1, 2, 3)]
        rows = self.query(
            "MATCH (p:SecPublication)-[:ACTIVE]->(g:SecGeneration) WHERE p.id IN $ids RETURN p.id AS publicationId,g",
            ids=publications,
        )
        result = {identity: {} for identity in identities}
        for row in rows:
            identity, stage = row["publicationId"].rsplit(":", 1)
            generation = dict(row["g"])
            result[identity][stage] = {**generation, "generationId": generation["id"]}
        return [{**filing, "stages": result[identity]} for filing, identity in zip(filings, identities, strict=True)]

    def save_records(self, generation, filing_id, stage, records):
        for offset in range(0, len(records), 100):
            batch = []
            for record in records[offset : offset + 100]:
                batch.append(
                    {
                        "id": record["id"],
                        "type": record["type"],
                        "generationId": generation,
                        "filingId": filing_id,
                        "stage": stage,
                        "data": json.dumps(
                            {
                                **record,
                                "generationId": generation,
                                "filingId": filing_id,
                            },
                            ensure_ascii=False,
                        ),
                    }
                )
            self.query(
                "UNWIND $rows AS row MERGE (n:SecRecord {id:row.id}) SET n += row",
                rows=batch,
            )

    def records(self, generation, kind=None):
        rows = self.query(
            "MATCH (r:SecRecord {generationId:$g}) WHERE $kind IS NULL OR r.type=$kind RETURN r.data AS data ORDER BY r.id",
            g=generation,
            kind=kind,
        )
        if rows or kind not in (None, "Item"):
            return [json.loads(row["data"]) for row in rows]
        # Older stage-1 runs saved a second copy as a SecRecord. New runs
        # read the published Item nodes through the scoped Filing relationship.
        items = self.query(
            """MATCH (g:SecGeneration {id:$g,stage:1})
            MATCH (:Filing {id:g.filingId})-[:HAS_ITEM]->(item:Item {generationId:g.id,filingId:g.filingId})
            RETURN properties(item) AS item ORDER BY item.id""",
            g=generation,
        )
        return [item_record(row["item"]) for row in items]

    def publish(self, request, stage, generation, counts, config_hash, *, model2_quality=None):
        # Serializes publication; verifies model-2 still references the active model-1.
        with self.driver.session(database=self.database) as session:

            def commit(tx):
                pid = f"{request.filing_id}:{stage}"
                run = tx.run(
                    "MATCH (r:SecRun {id:$id}) SET r.lock=coalesce(r.lock,0)+1 RETURN r.status AS status,r.executionToken AS token",
                    id=request.runId,
                ).single()
                if (
                    not run
                    or run["status"] != "RUNNING"
                    or run["token"] != request.executionToken
                ):
                    raise InterruptedError(
                        "Publication fenced by cancellation or newer execution"
                    )
                tx.run(
                    "MERGE (dependency:SecPublication {id:$id}) SET dependency.lock=coalesce(dependency.lock,0)+1",
                    id=f"{request.filing_id}:1",
                ).consume()
                tx.run(
                    "MERGE (p:SecPublication {id:$pid}) SET p.lock=coalesce(p.lock,0)+1",
                    pid=pid,
                ).consume()
                if stage == 2:
                    row = tx.run(
                        "MATCH (p:SecPublication {id:$id})-[:ACTIVE]->(g) RETURN g.id AS id",
                        id=f"{request.filing_id}:1",
                    ).single()
                    if not row or row["id"] != request.inputGenerationId:
                        raise ValueError(
                            "Model 1 changed during extraction; model 2 cannot publish"
                        )
                tx.run(
                    "MERGE (g:SecGeneration {id:$id}) SET g += $props",
                    id=generation,
                    props={
                        **((model2_quality or {}) if stage == 2 else {}),
                        **({"searchableChunks": counts.get("chunks", 0)} if stage == 1 else {}),
                        "filingId": request.filing_id,
                        "stage": stage,
                        "sourceHash": request.sourceHash or "",
                        "inputGenerationId": request.inputGenerationId or "",
                        "configHash": config_hash,
                        "runId": request.runId,
                        "counts": json.dumps(counts),
                    },
                ).consume()
                tx.run(
                    "MATCH (p:SecPublication {id:$pid}) OPTIONAL MATCH (p)-[old:ACTIVE]->() DELETE old WITH p MATCH (g:SecGeneration {id:$id}) MERGE (p)-[:ACTIVE]->(g)",
                    pid=pid,
                    id=generation,
                ).consume()
                tx.run(
                    'MERGE (r:SecRun {id:$id}) SET r.status="SUCCEEDED", r.generationId=$g, r.counts=$counts',
                    id=request.runId,
                    g=generation,
                    counts=json.dumps(counts),
                ).consume()

            session.execute_write(commit)
