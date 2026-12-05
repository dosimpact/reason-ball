"""Seed a new disposable Neo4j for the SEC Gemma Bruno collection."""

import json

from llama_index.core.schema import TextNode

from domains.sec_modeling import lexical_pilot
from domains.sec_modeling.embedding import DIMENSIONS, INPUT_VERSION
from domains.sec_modeling.pilot_indexes import INDEX_POLICY, create_indexes
from domains.sec_modeling.store import GraphStore
from domains.sec_modeling.vector import Neo4jVectorIndex


def main():
    graph = GraphStore()
    try:
        graph.initialize(allow_migration=True)
        graph.query("""CREATE VECTOR INDEX sec_evidence_embedding IF NOT EXISTS
            FOR (v:SecVector) ON v.embedding OPTIONS {indexConfig: {`vector.dimensions`:1536,`vector.similarity_function`:'cosine'}}""")
        filings = [
            "filing:0000320193:0000320193-26-000026",
            "filing:0001045810:0001045810-26-000021",
        ]
        for i, filing in enumerate(filings):
            digest = f"sec-fixture-{i}"
            graph.query(
                """CREATE (:SecPublication {id:$publication1})-[:ACTIVE]->(:SecGeneration {id:$first,stage:1,filingId:$filing}),
               (:SecPublication {id:$publication2})-[:ACTIVE]->(:SecGeneration {id:$second,stage:2,filingId:$filing,inputGenerationId:$first}),
               (:SecVector {id:$evidence,generationId:$second,filingId:$filing,kind:'chunk',
                  text:'Revenue increased as demand for cooling racks grew.',
                  metadata:'{}',embedding:$legacy,embeddingModel:'text-embedding-3-small'})""",
                publication1=filing + ":1",
                publication2=filing + ":2",
                first=digest + ":1",
                second=digest + ":2",
                filing=filing,
                evidence=digest + ":existing",
                legacy=[0.1] * 1536,
            )
        index = Neo4jVectorIndex(
            index_name="statement",
            generation_id="sec-fixture-0:2",
            filing_id=filings[0],
        )
        index.add_embeddings(
            [
                TextNode(
                    id_="new-statement",
                    text="Cooling rack demand increased reported revenue.",
                )
            ]
        )
        index.close()
        prefix = "sec-pilot:gemma-bruno"
        row = {
            "id": prefix + ":chunk",
            "text": "Cooling rack demand increased reported revenue.",
            "filingId": filings[0],
            "vectorId": "vector:ALPHA",
            "sourceGenerationId": "sec-fixture-0:2",
            "filingDate": "2025-02-15",
            "form": "10-K",
            "sourceUrl": "https://www.sec.gov/Archives/edgar/data/1/a.htm",
            "ticker": "ALPHA",
            "entities": ["product:cooling"],
            "ruleEdges": [],
            "structuredEdges": [],
        }
        stats = lexical_pilot._ensure_vectors(graph, prefix, [row])
        row["lookupId"] = prefix + ":vector:" + row["embeddingKey"]
        lexical_pilot._publish_generation(
            graph,
            prefix,
            {
                "structured": False,
                "chunks": 1,
                "embeddingInputVersion": INPUT_VERSION,
                "candidatePolicy": INDEX_POLICY,
            },
            [row],
        )
        print(
            json.dumps(
                {
                    "stats": stats,
                    "indexes": create_indexes(graph, prefix),
                    "dimensions": DIMENSIONS,
                }
            )
        )
    finally:
        graph.close()


if __name__ == "__main__":
    main()
