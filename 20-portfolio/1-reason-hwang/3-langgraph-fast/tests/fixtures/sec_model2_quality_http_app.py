"""Authenticate and read real atomic publication metadata from an isolated graph."""

import os
from uuid import uuid4

from fastapi import FastAPI

from domains.sec_modeling.contracts import ModelingRequest
from domains.sec_modeling.model2_policy import (
    UNRESOLVED_FACT_POLICY,
    extraction_policy_hash,
    runtime_policy_hash,
)
from domains.sec_modeling.store import GraphStore
from server.routers import sec_modeling

if os.getenv("SEC_MODEL2_QUALITY_HTTP_FIXTURE") != "owned-disposable-graph":
    raise RuntimeError("The verification fixture requires an owned disposable graph")

store = GraphStore()
try:
    store.initialize()
    filing = {
        "cik": "0000000001",
        "accessionNo": "0000000001-26-000043",
        "sourceHash": "a" * 64,
    }
    model1 = ModelingRequest(
        **filing,
        runId=uuid4().hex,
        executionToken=uuid4().hex,
    )
    model1_generation = uuid4().hex
    store.claim(model1.runId, model1.executionToken)
    store.publish(model1, 1, model1_generation, {"items": 1}, "b" * 64)
    model2 = ModelingRequest(
        **filing,
        runId=uuid4().hex,
        executionToken=uuid4().hex,
        inputGenerationId=model1_generation,
    )
    store.claim(model2.runId, model2.executionToken)
    store.publish(
        model2,
        2,
        uuid4().hex,
        {"Chunk": 9, "Statement": 31},
        "c" * 64,
        model2_quality={
            "extractionPolicyHash": extraction_policy_hash(),
            "lexicalPolicyHash": runtime_policy_hash(),
            "unresolvedFactPolicy": UNRESOLVED_FACT_POLICY,
            "unresolvedFactChunks": 4,
            "unresolvedFactStatements": 1,
        },
    )
finally:
    store.close()

app = FastAPI()
app.include_router(sec_modeling.router)
