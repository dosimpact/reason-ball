"""Fixture service for the authenticated SEC pilot HTTP contract."""

import json
import os
from contextlib import contextmanager

from fastapi import FastAPI

from domains.sec_modeling import lexical_pilot
from domains.sec_modeling.embedding import DIMENSIONS, INPUT_VERSION
from server.research_canvas.router import router as canvas_router
from server.routers import sec_modeling

SOURCE_A = "https://www.sec.gov/Archives/edgar/data/1/a.htm"
SOURCE_B = "https://www.sec.gov/Archives/edgar/data/2/b.htm"


def _hit(ticker, url, text, edges=()):
    return {
        "data": json.dumps({
            "id": ticker, "ticker": ticker, "filingId": f"filing:{ticker}",
            "vectorId": f"vector:{ticker}", "sourceGenerationId": f"generation:{ticker}",
            "filingDate": "2025-02-15", "sourceUrl": url, "form": "10-K",
            "entities": ["product:cooling"], "ruleEdges": [], "structuredEdges": list(edges),
        }),
        "text": text,
    }


class FixtureGraph:
    def records(self, prefix, kind):
        if prefix != "sec-pilot:bruno-fixture" or kind != "PilotManifest":
            return []
        return [{"structured": True, "embeddingInputVersion": INPUT_VERSION}]

    def query(self, cypher, **params):
        if params["asOf"] < "2025-02-15" or params["forms"] == ["10-Q"]:
            return []
        alpha = _hit("ALPHA", SOURCE_A, "Alpha builds cooling racks.")
        if "PILOT_MENTIONS" not in cypher:
            return [alpha]
        quote = "Beta uses Alpha cooling racks."
        beta = _hit("BETA", SOURCE_B, quote, [{
            "source": "cik:0000000002", "target": "product:cooling",
            "relation": "uses", "quote": quote,
        }])
        return [{**beta, "seed": "ALPHA", "entity": "product:cooling"}]


@contextmanager
def fixture_store():
    yield FixtureGraph()


sec_modeling.store = fixture_store
lexical_pilot.resolve_live_query_vector = lambda query, precomputed=None: ([1.0] * DIMENSIONS, {"cacheHit": False})
os.environ["SEC_MODELING_KEY"] = "fixture-only"
os.environ.pop("SEC_LEXICAL_PILOT_GENERATION", None)
app = FastAPI()
app.include_router(sec_modeling.router)
app.include_router(canvas_router, prefix="/research-canvas/data")
