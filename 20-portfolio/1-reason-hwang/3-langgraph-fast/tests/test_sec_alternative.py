import json
from datetime import date

import pytest

from domains.research_canvas import sec_alternative as alternative
from domains.research_canvas.data import ResearchCanvasDataError


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "We purchase electrolyzers from Alpha Components Inc.",
            ("부품·장비 조달", "Alpha Components Inc"),
        ),
        (
            "We do not purchase electrolyzers from Alpha Components Inc.",
            ("언급 · 거래 미확인", None),
        ),
        (
            "We may purchase electrolyzers from Alpha Components Inc.",
            ("언급 · 거래 미확인", None),
        ),
        (
            "We are the production tool of record at a leading electrolyzers customer, and we expect orders later.",
            ("고객 관계 명시 · 고객사 익명", None),
        ),
        (
            "We depend on a limited source of electrolyzers.",
            ("의존·조달 위험 언급", None),
        ),
        (
            "We do not depend on a single source of electrolyzers.",
            ("의존·조달 문맥 · 관계 미확인", None),
        ),
        (
            "Demand for electrolyzers may exceed the available capacity at our sites.",
            ("수요·공급능력 위험 언급", None),
        ),
        (
            "Demand for electrolyzers increased in the industry.",
            ("수요·시장 동향 언급", None),
        ),
        (
            "Our manufacturing business offers electrolyzers.",
            ("발행사 공급 사업 언급", None),
        ),
        (
            "Alpha Components Inc. and Beta Holdings PLC discussed electrolyzers at the forum.",
            ("언급 · 거래 미확인", None),
        ),
    ],
)
def test_relations_require_specific_original_wording(text, expected):
    assert alternative._claim(text, r"\belectrolyzers\b") == expected


def test_excerpt_requires_terms_in_same_sentence_and_does_not_presume_ai():
    [(term, context)] = alternative._query_terms('데이터센터 "liquid immersion" 비교')
    separated = "<p>These data centers opened last year.</p><p>Liquid immersion is a method used in the market.</p>"
    assert alternative._excerpt(separated, term, context) is None
    quoted = "Our product provides liquid immersion cooling for data centers."
    result = alternative._excerpt(f"<p>{quoted}</p>", term, context)
    assert result is not None
    assert result["excerpt"] == quoted and result["explicitAi"] is False
    assert result["evidenceClass"] == "발행사 공급 사업 언급"


def _hit(cik, filed="2024-12-24", period="2024-09-30"):
    accession = f"{cik:010}-24-000001"
    return {
        "_id": f"{accession}:annual.htm",
        "_source": {
            "adsh": accession,
            "sequence": 1,
            "form": "10-K",
            "file_date": filed,
            "period_ending": period,
            "ciks": [f"{cik:010}"],
            "display_names": [f"Test Company {cik}  (CIK {cik:010})"],
        },
    }


@pytest.mark.asyncio
async def test_builds_local_graph_with_distinct_issuers_and_verified_citations(
    monkeypatch,
):
    eligible = [_hit(1), _hit(2)]
    ineligible = [_hit(3, "2025-01-02"), _hit(4, "2023-12-01")]
    downloads = []

    def read(url, *, params=None, **_):
        if url == alternative._SEARCH:
            assert params is not None
            assert params["q"] == '"electrolyzers"'
            assert params["forms"] == "10-K"
            assert params["enddt"] == "2024-12-31"
            return json.dumps({"hits": {"hits": [*ineligible, *eligible]}})
        downloads.append(url)
        return (
            "<p>We purchase electrolyzers from Alpha Components Inc.</p>"
            if len(downloads) == 1
            else ("<p>Demand for electrolyzers increased in the industry.</p>")
        )

    monkeypatch.setattr(alternative, "read_source", read)
    payload = await alternative.filing_alternative(
        '2024-12-31 기준 10-K 각 회사 "electrolyzers" 비교'
    )
    assert payload["mode"] == "edgar_request_graph"
    assert payload["asOf"] == "2024-12-31"
    assert len(downloads) == len(payload["rows"]) == 2
    assert [row["sourceUrl"] for row in payload["rows"]] == downloads
    assert all(
        row["reportDate"] == "2024-09-30" and row["sharedMention"]
        for row in payload["rows"]
    )
    assert [
        [edge[0], edge[1]] for edge in payload["edges"] if edge[1] == "부품·장비 조달"
    ] == [
        ["cik:0000000001", "부품·장비 조달"],
    ]
    assert len([edge for edge in payload["edges"] if edge[1] == "mentions"]) == 2


@pytest.mark.asyncio
async def test_search_and_document_unavailability_are_reported_differently(monkeypatch):
    def read(url, *, params=None, **_):
        if params and "battery" in params["q"]:
            return json.dumps({"hits": {"hits": [_hit(1)]}})
        raise ResearchCanvasDataError("provider error")

    monkeypatch.setattr(alternative, "read_source", read)
    payload = await alternative.filing_alternative("2024-12-31 기준 배터리와 리튬 비교")
    assert payload["rows"] == []
    assert "일부 공시 원문을 열지 못했습니다" in payload["scopeNote"]
    assert "EDGAR 검색에 연결하지 못했습니다" in payload["scopeNote"]
    assert (
        alternative._filing(_hit(1, period="2025-01-01"), date(2024, 12, 31), ["10-K"])[
            "reportDate"
        ]
        is None
    )


def test_published_source_unavailable_preserves_fallback(monkeypatch):
    from neo4j.exceptions import ServiceUnavailable

    from domains.sec_modeling import lexical_pilot

    opened = []

    class Unreachable:
        def __init__(self):
            opened.append("open")

        def records(self, generation, kind):
            assert generation == "sec-pilot:test" and kind == "PilotManifest"
            raise ServiceUnavailable()

        def close(self):
            opened.append("closed")

    monkeypatch.setattr(lexical_pilot, "GraphStore", Unreachable)
    request = lexical_pilot.PilotQuery(
        generationId="test", mode="B", query="cooling", asOf=date(2024, 12, 31)
    )
    with pytest.raises(lexical_pilot.PilotUnavailable):
        lexical_pilot.search_published(request)
    assert opened == ["open", "closed"]


def test_ai_data_center_scope_separates_same_sentence_same_paragraph_and_generic():
    [(term, context)] = alternative._query_terms("AI 데이터센터 냉각")
    generic = "Our Data Centers business offers efficient cooling solutions."
    ai = "This equipment targets AI data centers."
    liquid_cooling = "The equipment provides direct liquid cooling."
    separate = alternative._excerpt(
        f"<p>{ai}</p><p>{generic}</p>", term, context, ai_requested=True
    )
    paragraph = alternative._excerpt(
        f"<p>{ai} {liquid_cooling}</p><p>{generic}</p>",
        term,
        context,
        ai_requested=True,
    )
    sentence = alternative._excerpt(
        "<p>We provide direct liquid cooling for AI data centers.</p>",
        term,
        context,
        ai_requested=True,
    )
    assert separate is not None and paragraph is not None and sentence is not None
    assert separate["aiEvidenceScope"] is None
    assert paragraph["aiEvidenceScope"] == "paragraph"
    assert paragraph["excerpt"] == f"{ai} {liquid_cooling}"
    assert sentence["aiEvidenceScope"] == "sentence"


@pytest.mark.parametrize(
    ("sentence", "party"),
    [
        (
            "A joint development agreement between Example and Beta Systems to accelerate advanced battery production.",
            "Beta Systems",
        ),
        (
            "A proposed joint development agreement between Example and Beta Systems to accelerate advanced battery production.",
            None,
        ),
        (
            "A joint development agreement between Other Vendor and Beta Systems to accelerate advanced battery production.",
            None,
        ),
        (
            "A joint development agreement between Example and Beta Systems to accelerate new charging products.",
            None,
        ),
    ],
)
def test_named_collaboration_requires_issuer_product_and_explicit_agreement(
    sentence, party
):
    label, actual = alternative._claim(sentence, r"\bbattery\b", "Example Inc.  (EXAM)")
    assert actual == party
    assert (label == "개발 협업 명시") == (party is not None)


def test_exhibit_must_be_the_right_filing_form_and_document_type():
    hit = _hit(1)
    hit["_source"].update({"form": "8-K", "file_type": "EX-99.1", "sequence": "2"})
    row = alternative._filing(hit, date(2024, 12, 31), ["8-K"])
    assert row["form"] == "8-K" and row["exhibit"] == "EX-99.1"
    for form in ("EX-10.1", "EX-99.1.example", "8-K"):
        hit["_source"]["file_type"] = form
        assert alternative._filing(hit, date(2024, 12, 31), ["8-K"]) is None


def test_excerpt_preserves_company_abbreviation_in_original_sentence():
    [(term, context)] = alternative._query_terms("AI 데이터센터 냉각")
    original = (
        "Through a project with Example Co. Ltd., we are developing liquid cooling "
        "for AI data centers."
    )
    quote = alternative._excerpt(
        f"<p>{original} Current plans may change.</p>", term, context, ai_requested=True
    )
    assert quote is not None
    assert quote["excerpt"] == original
    assert quote["evidenceClass"] == "개발 계획·검증 단계"


def test_chat_cites_each_distinct_attachment_within_one_filing():
    from graph.agents.research_canvas_agent.nodes.turn_execution import (
        _append_sec_pilot_evidence_links,
    )

    archive = "https://www.sec.gov/Archives/edgar/data/1/000000000124000001"
    base = {
        "filingId": "0000000001-24-000001",
        "ticker": "Example Inc.",
        "form": "8-K",
        "filingDate": "2024-12-24",
        "topic": "battery",
    }
    rows = [
        {**base, "exhibit": exhibit, "evidenceUrl": f"{archive}/{exhibit}.htm"}
        for exhibit in ("EX-99.1", "EX-99.2")
    ]
    answer = _append_sec_pilot_evidence_links(
        "출처", {"originals": {"tool": "sec_originals", "payload": {"rows": rows}}}
    )
    assert all(row["evidenceUrl"] in answer for row in rows)


@pytest.mark.parametrize(
    ("text", "linked"),
    [
        (
            "BitSink, which we acquired on September 10, 2026, designs, manufactures and services modular data center infrastructure, liquid cooling systems and electrical equipment for artificial intelligence (“AI”) and high-performance computing (“HPC”) workloads.",
            True,
        ),
        (
            "Our liquid cooling systems and data centre hardware for (AI) workloads are in testing.",
            True,
        ),
        (
            "We design data center equipment and liquid cooling units for artificial intelligence.",
            True,
        ),
        (
            "We offer liquid cooling systems for modular data centers and unrelated services for AI.",
            False,
        ),
        (
            "We offer liquid cooling for data centers, and consulting services for AI.",
            False,
        ),
        ("We offer liquid cooling for data centers and AI software.", False),
        (
            "We offer liquid cooling for data centers. We provide tools for AI developers.",
            False,
        ),
        ("We do not produce data center liquid cooling systems for AI.", False),
    ],
)
def test_product_purpose_is_not_a_transaction(text, linked):
    [(term, ctx)] = alternative._query_terms("AI 데이터센터 냉각")
    result = alternative._excerpt(f"<p>{text}</p>", term, ctx, ai_requested=True)
    assert result is not None
    assert result["explicitAi"] is linked
    assert result["party"] is None


def test_nested_company_suffix_does_not_split():
    text = "With Example Pte. Ltd. (formerly known as Other Pte. Ltd.), our joint ventures supply liquid cooling systems for AI data centers."
    assert list(alternative._split_sentences([text])) == [text]


def test_own_facility_cooling_constraint_is_not_supply():
    label, party = alternative._claim(
        "If water becomes scarce at our data centers, we may need to invest in liquid cooling.",
        r"cooling",
    )
    assert label == "수요·공급능력 위험 언급" and party is None
