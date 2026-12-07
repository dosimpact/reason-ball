from dataclasses import replace
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

from domains.tenk.document_structure import (
    ITEM_CODES,
    SUPPORTED_FILING_FORMS,
    FilingMetadata,
    display_text,
    parse_document,
    parse_filing_document,
    sanitize_html,
)
from scripts.tenk_model1_sample import SAMPLES

META = FilingMetadata(
    "0001834584",
    "Coupang",
    "CPNG",
    "0001834584-26-000024",
    "2026-02-26",
    "2025-12-31",
    "https://www.sec.gov/example.htm",
)


def document(body: str, form_type: str = "10-K") -> bytes:
    return (
        "<html><body><ix:header><ix:hidden>"
        '<ix:nonNumeric name="dei:EntityCentralIndexKey">0001834584</ix:nonNumeric>'
        f'<ix:nonNumeric name="dei:DocumentType">{form_type}</ix:nonNumeric>'
        '<ix:nonNumeric name="dei:DocumentPeriodEndDate">December 31, 2025</ix:nonNumeric>'
        "</ix:hidden></ix:header>" + body + "</body></html>"
    ).encode()


def test_excludes_toc_preserves_table_and_unwraps_inline_fact():
    raw = document(
        '<div><a href="#actual">Item 1. Business</a></div>'
        '<div id="actual">Item 1. Business</div><p>A <b>retailer</b>.</p>'
        '<div>Item 1A. Risk Factors</div><table><tr><th>Revenue</th><td colspan="2"><ix:nonFraction>26,312</ix:nonFraction></td></tr></table>'
        "<div>SIGNATURES</div><p>Director</p>"
    )
    result = parse_document(raw, META)
    items = result["nodes"][2:]
    assert [item["properties"]["itemCode"] for item in items] == ["1", "1A"]
    assert "26,312" in items[1]["properties"]["text"]
    assert "Revenue\t26,312" in items[1]["properties"]["text"]
    assert '<td colspan="2">26,312</td>' in items[1]["properties"]["displayHtml"]
    assert "ix:" not in items[1]["properties"]["displayHtml"]
    assert "Director" not in items[1]["properties"]["text"]
    assert result["summary"]["excludedTrailingCharacters"] > 0
    assert [edge["type"] for edge in result["relationships"]] == [
        "FILED",
        "HAS_ITEM",
        "HAS_ITEM",
    ]


@pytest.mark.parametrize(
    "body",
    [
        "<p>No Items</p>",
        "<div>Item 1. Business</div><div>Item 1. Business again</div>",
        "<div>Item 1. Business</div><div>Item 8. Financials</div><div>Item 7. MD&amp;A</div>",
    ],
)
def test_rejects_ambiguous_boundaries(body):
    with pytest.raises(ValueError, match="boundaries"):
        parse_document(document(body), META)


def test_rejects_identity_mismatch_and_incomplete_strict_sample():
    raw = document("<div>Item 1. Business</div>")
    with pytest.raises(ValueError, match="Metadata does not match"):
        parse_document(raw, replace(META, cik="0000320193"))
    with pytest.raises(ValueError, match="Incomplete sample"):
        parse_document(raw, META, expected_codes=ITEM_CODES)


def test_filing_period_accepts_english_day_first_inline_date():
    raw = document("<div>Item 1. Business</div><p>Reported activity.</p>").replace(
        b"December 31, 2025",
        b'<ix:nonnumeric name="dei:CurrentFiscalYearEndDate">31 December</ix:nonnumeric> 2025',
    )
    parse_filing_document(raw, META)
    with pytest.raises(ValueError, match="Metadata does not match source dei:documentperiodenddate"):
        parse_filing_document(raw, replace(META, report_date="2025-12-30"))


@pytest.mark.parametrize(
    ("continuations", "error"),
    [
        (
            (
                b'<ix:continuation id="year" continuedAt="suffix">, </ix:continuation>'
                b'<ix:continuation id="suffix">2025</ix:continuation>'
            ),
            None,
        ),
        (b'<ix:continuation id="year">, 2024</ix:continuation>',
         "Metadata does not match source dei:documentperiodenddate"),
        (b'<div id="year">, 2025</div>', "Invalid Inline XBRL filing date continuation"),
        (b'<ix:continuation id="year">, 2025</ix:continuation><div id="year"></div>',
         "Invalid Inline XBRL filing date continuation"),
        (b'<ix:continuation id="year" continuedAt="missing">, 2025</ix:continuation>',
         "Invalid Inline XBRL filing date continuation"),
        (b'<ix:continuation id="year" continuedAt="year">, 2025</ix:continuation>',
         "Cyclic Inline XBRL filing date continuation"),
    ],
)
def test_filing_period_requires_a_valid_inline_continuation_chain(continuations, error):
    raw = document("<div>Item 1. Business</div><p>Reported activity.</p>").replace(
        b'<ix:nonNumeric name="dei:DocumentPeriodEndDate">December 31, 2025</ix:nonNumeric>',
        b'<ix:nonNumeric name="dei:DocumentPeriodEndDate" continuedAt="year">December 31</ix:nonNumeric>'
        + continuations,
    )
    if error is None:
        parse_filing_document(raw, META)
    else:
        with pytest.raises(ValueError, match=error):
            parse_filing_document(raw, META)


@pytest.mark.parametrize("form", SUPPORTED_FILING_FORMS)
def test_primary_document_retains_provenance_for_each_supported_form(form):
    from domains.sec_modeling.chunking import item_search_chunks

    base_form = form.removesuffix("/A")
    item = "2.02" if base_form == "8-K" else "1"
    raw = document(
        f"<h2>Item {item}. Operating results</h2><p>Demand improved in Q4.</p>",
        base_form,
    )
    result = parse_filing_document(raw, replace(META, form_type=form))
    filing = result["nodes"][1]["properties"]
    source = result["nodes"][2]["properties"]
    assert filing["formType"] == form
    assert filing["accessionNo"] == META.accession_no
    assert filing["id"] in source["id"]
    assert (item, "Item") == (source["itemCode"], result["nodes"][2]["labels"][0])
    assert "Demand improved in Q4." in " ".join(item_search_chunks(source))


def test_quarterly_item_ids_preserve_distinct_parts():
    raw = document(
        "<div><section><h2>PART I — FINANCIAL INFORMATION</h2>"
        "<h3>Item 1. Financial Statements</h3>"
        "<table><tr><th>Revenue</th><td>42</td></tr></table></section>"
        "<section>"
        "<h2>PART II — OTHER INFORMATION</h2><h3>Item 1. Legal Proceedings</h3>"
        "<p>A case was dismissed.</p></section></div>",
        "10-Q",
    )
    result = parse_filing_document(raw, replace(META, form_type="10-Q"))
    financial, legal = [node["properties"] for node in result["nodes"][2:]]
    assert financial["id"].endswith(":I:1") and legal["id"].endswith(":II:1")
    assert "Revenue\t42" in financial["text"]
    assert "PART II" not in financial["text"]
    assert "A case was dismissed." in legal["text"]


def test_amendment_without_item_boundaries_preserves_explanatory_text():
    raw = b"<html><body><h2>Explanatory Note</h2><p>Directors signed the updated exhibit.</p></body></html>"
    metadata = replace(META, form_type="8-K/A", filing_date=None, report_date=None)
    result = parse_filing_document(raw, metadata)
    assert result["nodes"][1]["properties"]["filingDate"] is None
    assert result["nodes"][1]["properties"]["reportDate"] is None
    item = result["nodes"][2]["properties"]
    assert item["itemCode"] == "BODY"
    assert "Directors signed the updated exhibit." in item["text"]


def test_filing_rejects_conflicting_embedded_type_and_empty_body():
    with pytest.raises(ValueError, match="dei:documenttype"):
        parse_filing_document(document("<p>Annual report.</p>", "10-K"), replace(META, form_type="10-Q/A"))
    with pytest.raises(ValueError, match="no supported visible text"):
        parse_filing_document(b"<html><body><script>hidden()</script></body></html>", META)


def test_joint_filing_keeps_expected_issuer_identity():
    raw = b"""<html><body><ix:header><ix:hidden>
      <ix:nonnumeric name="dei:EntityCentralIndexKey" contextRef="primary">0001834584</ix:nonnumeric>
      <ix:nonnumeric name="dei:EntityCentralIndexKey" contextRef="co-filer">0000815097</ix:nonnumeric>
      <ix:nonnumeric name="dei:DocumentType" contextRef="primary">8-K/A</ix:nonnumeric>
      <ix:nonnumeric name="dei:DocumentType" contextRef="co-filer">8-K</ix:nonnumeric>
      <ix:nonnumeric name="dei:DocumentPeriodEndDate" contextRef="primary" format="ixt:datemonthdayyear">12/31/25</ix:nonnumeric>
      <ix:nonnumeric name="dei:DocumentPeriodEndDate" contextRef="co-filer">2025-11-30</ix:nonnumeric>
    </ix:hidden></ix:header><p>Joint registrant event.</p></body></html>"""
    result = parse_filing_document(raw, replace(META, form_type="8-K/A"))
    assert result["nodes"][0]["properties"]["cik"] == META.cik
    assert result["nodes"][2]["properties"]["text"] == "Joint registrant event."


def test_sanitizer_removes_active_and_hidden_content_preserves_inline_text():
    dirty = """<div onclick="alert(1)" style="text-align:right; background-image:url(https://bad);width:50%">
      <script>alert(1)</script><iframe src="https://bad"></iframe>
      <ix:header><ix:hidden><span>secret context</span></ix:hidden></ix:header>
      <span style="display:none">hidden duplicate</span><xbrli:context>context</xbrli:context>
      <a href="javascript:alert(1)">visible</a><img src="https://bad">
      <ix:nonFraction><span>26</span>,<span>312</span></ix:nonFraction></div>"""
    clean = sanitize_html(dirty)
    assert "26,312" in display_text(clean)
    assert "visible" in display_text(clean)
    assert "text-align:right" in clean and "width:50%" in clean
    for forbidden in [
        "onclick",
        "<script",
        "<iframe",
        "<img",
        "javascript:",
        "https://bad",
        "secret context",
        "hidden duplicate",
        "xbrli:",
        "ix:",
    ]:
        assert forbidden not in clean


@pytest.mark.parametrize("filename,metadata", SAMPLES)
def test_supplied_reports_when_available(filename, metadata):
    path = Path(__file__).resolve().parents[2] / "docs/human-docs/1-sec-분석" / filename
    if not path.exists():
        pytest.skip("User-provided report is not part of committed fixtures")
    result = parse_document(path.read_bytes(), metadata, expected_codes=ITEM_CODES)
    assert len(result["nodes"]) == 25
    assert len(result["relationships"]) == 24
    assert result["summary"]["excludedTrailingCharacters"] > 0
    items = {
        node["properties"]["itemCode"]: node["properties"]
        for node in result["nodes"][2:]
    }
    assert len(items["1"]["text"]) > 1000
    assert len(items["1A"]["text"]) > 1000
    assert "<table" in items["15" if metadata.ticker == "NVDA" else "8"]["displayHtml"]
    assert len(items["16"]["text"]) < 2000
    for item in items.values():
        soup = BeautifulSoup(item["displayHtml"], "html.parser")
        assert not soup.find(["script", "iframe", "img"])
        assert not any(":" in tag.name for tag in soup.find_all(True))
        assert item["text"] == display_text(item["displayHtml"])
    if metadata.ticker == "CPNG":
        assert items["8"]["text"].count("26,312") >= 1
        assert "Executive Compensation" in items["11"]["title"]


def test_preview_resolves_cross_item_links_without_changing_payload(tmp_path):
    from copy import deepcopy

    from scripts.tenk_model1_sample import export_previews

    payload = {
        "nodes": [
            {
                "labels": ["Item"],
                "properties": {
                    "itemCode": "1",
                    "title": "Business",
                    "displayHtml": '<p id="local">Business</p><a href="#local">Here</a><a href="#financials">Financials</a><a href="#toc">Contents</a>',
                },
            },
            {
                "labels": ["Item"],
                "properties": {
                    "itemCode": "8",
                    "title": "Financials",
                    "displayHtml": '<p id="financials">Revenue</p>',
                },
            },
        ]
    }
    original = deepcopy(payload)
    export_previews(tmp_path, payload, META)
    standalone = BeautifulSoup(
        (tmp_path / "cpng/item-1.html").read_text(), "html.parser"
    )
    combined = BeautifulSoup(
        (tmp_path / "cpng/preview.html").read_text(), "html.parser"
    )
    assert standalone.find("a", href="#local") is not None
    assert standalone.find("a", href="preview.html#financials") is not None
    assert combined.find("a", href="#financials") is not None
    assert standalone.find("a", href="#toc") is None
    assert combined.find("a", href="#toc") is None
    assert "Contents" in combined.get_text()
    assert payload == original


def test_linked_toc_resolves_nested_targets_and_shared_page_anchor():
    raw = document(
        '<table><tr><td>Item 1:</td><td><a href="#business">Business</a></td></tr>'
        '<tr><td>Item 1A:</td><td><a href="#shared">Risk Factors</a></td></tr>'
        '<tr><td>Item 1B:</td><td><a href="#shared">Unresolved Comments</a></td></tr></table>'
        '<div><p id="business">Item 1: Business</p><p>Business evidence.</p></div>'
        '<div id="shared"></div><p>Item 1A: Risk Factors</p><p>Risk evidence.</p>'
        '<p>Item 1B: Unresolved Comments</p><p>Comments evidence.</p>'
    )
    codes = ("1", "1A", "1B")
    with pytest.raises(ValueError, match="boundaries"):
        parse_document(raw, META, expected_codes=codes)

    result = parse_document(raw, META, expected_codes=codes, linked_toc_fallback=True)
    items = [item["properties"] for item in result["nodes"][2:]]
    assert [item["itemCode"] for item in items] == list(codes)
    assert "Business evidence." in items[0]["text"]
    assert "Risk evidence." in items[1]["text"]
    assert "Comments evidence." not in items[1]["text"]
    assert "Comments evidence." in items[2]["text"]
