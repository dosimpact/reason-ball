"""Try selecting graph neighbors by semantic similarity within each seed."""
import argparse
import json
from unittest.mock import patch

from evaluate_sec_gemma_graph import ASSETS, evidence_rows, isolated_store, normalize, read
from domains.sec_modeling.lexical_pilot import PilotQuery, search
from domains.sec_modeling.pilot_query_vectors import resolve_live_query_vector


def semantic_neighbors(store, prefix, request, seeds):
    """Keep only same-generation, as-of valid two-hop co-mentions."""
    vector, _ = resolve_live_query_vector(request.query)
    return store.query(
        """UNWIND $seeds AS id
        MATCH (s:SecRecord:SecPilotChunk {id:id})-[:PILOT_MENTIONS]->(e:SecPilotEntity)
        WHERE s.generationId=$generation AND e.generationId=$generation
        CALL (s,e) {
            MATCH (e)<-[:PILOT_MENTIONS]-(c:SecPilotChunk)-[:PILOT_VECTOR]->(v)
            WHERE c.generationId=$generation AND c.filingDate <= $asOf
              AND (size($forms)=0 OR c.form IN $forms) AND c.filingId <> s.filingId
            WITH c,v,vector.similarity.cosine(v.gemmaEmbedding,$vector) AS sim
            ORDER BY sim DESC,c.id LIMIT 4
            RETURN c,v,sim
        }
        WITH c,v,collect({seed:s.id,entity:e.identity}) AS links,max(sim) AS sim
        ORDER BY sim DESC,c.id LIMIT 60
        UNWIND links[..4] AS link
        RETURN link.seed AS seed,link.entity AS entity,c.data AS data,v.text AS text
        ORDER BY sim DESC,c.id,seed,entity""",
        seeds=seeds, generation=prefix, vector=vector,
        asOf=request.asOf.isoformat(), forms=request.forms,
    )


def summarize(results, cases):
    summary = {}
    for case in cases:
        summary[case["id"]] = {}
        for name, output in results[case["id"]].items():
            rows = evidence_rows(output["items"])
            summary[case["id"]][name] = [
                next((i for i,row in enumerate(rows,1)
                      if row["issuer"] == expected["issuer"]
                      and row["accession"] == expected["accession"]
                      and normalize(expected["quote"]) in normalize(row["excerpt"])), None)
                for expected in case["required"]
            ]
    return summary


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--generation", default="sec-gemma-graph")
    args = parser.parse_args()
    cases = read(ASSETS / "gemma-graph-development.json")
    store = isolated_store()
    results = {}
    try:
        for item in cases:
            params = dict(generationId=args.generation, query=item["prompt"], asOf=item["asOf"], forms=item["forms"])
            request = PilotQuery(mode="B", **params)
            a = search(store, PilotQuery(mode="A", **params))
            b = search(store, request)
            with patch("domains.sec_modeling.lexical_pilot._graph_candidates", semantic_neighbors):
                candidate = search(store, request)
            results[item["id"]] = {"A": a, "B": b, "B-semantic": candidate}
    finally:
        store.close()
    metrics = summarize(results, cases)
    print(json.dumps(metrics, indent=2), flush=True)


if __name__ == "__main__":
    main()
