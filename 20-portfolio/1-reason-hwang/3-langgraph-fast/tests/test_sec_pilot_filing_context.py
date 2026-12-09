from domains.sec_modeling.pilot_filing_context import (
    MAX_CONTEXT_CHARACTERS,
    filing_context,
    synthesis_rows,
)


def test_expansion_keeps_ranked_excerpt_with_surrounding_source_claim():
    evidence = (
        "Background sentence. " * 110
        + "Article 12 is the governing clause. Certain products require an additional application. "
        + "It applies to a license in Region A and does not apply in Region B. "
        + "Further unrelated material. " * 150
    )
    excerpt = "Certain products require an additional application."
    context = filing_context(evidence, excerpt)
    assert len(context) <= MAX_CONTEXT_CHARACTERS
    assert context in evidence
    assert excerpt in context
    assert "Article 12 is the governing clause." in context
    assert "does not apply in Region B." in context


def test_expansion_never_relabels_or_reorders_ranked_passages():
    rows = [
        {
            "ticker": ticker,
            "filingId": f"filing:{ticker}:01",
            "form": "10-K",
            "filingDate": "2025-01-02",
            "itemCode": "1A",
            "paths": [],
            "excerpt": ticker * 500,
            "filingContext": ticker * 800,
        }
        for ticker in ("A", "B", "C", "D", "E", "F", "G", "H", "I")
    ]
    control = synthesis_rows(rows)
    treatment = synthesis_rows(rows, use_filing_context=True)
    assert (
        [item["ticker"] for item in control]
        == [item["ticker"] for item in treatment]
        == list("ABCDEFGH")
    )
    assert len(control[0]["excerpt"]) == 420
    assert "filingId" not in control[0]
    assert len(treatment[0]["excerpt"]) == 800
    assert treatment[0]["filingId"] == rows[0]["filingId"]
