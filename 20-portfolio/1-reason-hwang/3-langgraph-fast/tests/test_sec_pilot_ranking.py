"""Independent synthetic DEV cases for deterministic pilot ranking."""

from domains.sec_modeling.pilot_ranking import query_terms, rerank


def candidate(key, text, issuer="AAA", report="2025-12-31", edges=()):
    return {
        "vectorId": key,
        "text": text,
        "filingId": f"filing:{issuer}:{report}",
        "issuer": issuer,
        "reportDate": report,
        "structuredEdges": list(edges),
    }


def path(seed, target):
    return {
        "kind": "shared_entity",
        "evidenceIds": [seed, target],
        "entity": "product:widgets",
    }


def ranked(candidates, query, ranks=None, paths=None, top_k=10, mode="B"):
    return dict(
        rerank(
            candidates, ranks or {}, paths or {}, query=query, top_k=top_k, mode=mode
        )
    )


def test_bilingual_terms_retrieve_relevant_passage_and_preserve_acronyms():
    assert "supplier" in query_terms("ABC의 공급 위험은?")
    assert "license" in query_terms("What was the license?")
    assert "abc" in query_terms("ABC의 공급 위험은?")
    demo = {
        "weak": candidate("weak", "Company posture and general statements."),
        "strong": candidate(
            "strong", "ABC called out a supplier risk in the quarter.", "BBB"
        ),
    }
    assert list(
        ranked(
            demo, "ABC의 공급 위험은?", {"weak": {"vector": 1}, "strong": {"vector": 4}}
        )
    ) == [
        "strong",
        "weak",
    ]


def test_issuer_cap_is_independent_of_filing_and_passage_rank():
    demo = {
        **{
            f"dominant-{i}": candidate(
                f"dominant-{i}", "A widgets license.", report=str(i)
            )
            for i in range(5)
        },
        "BBB": candidate("BBB", "A product license.", "BBB"),
        "CCC": candidate("CCC", "A product license.", "CCC"),
    }
    chosen = ranked(demo, "widgets license", top_k=6)
    assert len(chosen) == 4
    assert sum(key.startswith("dominant-") for key in chosen) == 2


def test_neighborhood_needs_query_evidence_on_both_ends():
    demo = {
        "seed": candidate(
            "seed",
            "The widgets manufacturing license was announced in 2023.",
            report="2023-12-31",
        ),
        "target": candidate(
            "target",
            "The widgets manufacturing license ended in 2025.",
            report="2025-12-31",
        ),
        "noise": candidate("noise", "The executive officers received benefits.", "BBB"),
    }
    pathways = {"target": [path("seed", "target")], "noise": [path("seed", "noise")]}
    ranks = {"target": {"graph": 2}, "noise": {"graph": 1}}
    results = ranked(demo, "previous widgets license", ranks, pathways)
    base = ranked(demo, "previous widgets license", ranks, pathways, mode="A")
    assert results["noise"] == base["noise"]
    assert results["target"] > base["target"]
    current = ranked(demo, "widgets license", ranks, pathways)
    current_base = ranked(demo, "widgets license", ranks, pathways, mode="A")
    assert (
        results["target"] - base["target"] > current["target"] - current_base["target"]
    )


def test_mode_c_uses_only_verifiable_relation_quotes():
    quote = "We license widgets from External Firm."
    edge = {"relation": "licenses_from", "quote": quote}
    demo = {
        "verified": candidate("verified", quote, edges=[edge]),
        "unsupported": candidate(
            "unsupported", "The widgets license is under review.", "BBB", edges=[edge]
        ),
    }
    b = ranked(demo, "widgets license", mode="B")
    c = ranked(demo, "widgets license", mode="C")
    assert c["verified"] > b["verified"]
    assert c["unsupported"] == b["unsupported"]

def test_single_filing_retrieval_can_fill_the_requested_evidence_window():
    rows = {str(i): candidate(str(i), "Sourcing details for widgets.") for i in range(12)}
    assert len(ranked(rows, "sourcing", top_k=10)) == 10
