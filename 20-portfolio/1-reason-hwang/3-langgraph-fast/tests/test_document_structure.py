from dataclasses import replace
from hashlib import sha256
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

from domains.tenk import document_structure
from domains.tenk.document_structure import (
    ITEM_CODES,
    SUPPORTED_FILING_FORMS,
    FilingMetadata,
    display_text,
    normalize_filing_date,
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


def test_periodic_item_letters_may_follow_a_period():
    raw = document(
        "<div>Item 1. Business</div><p>Company description.</p>"
        "<div>Item 1.A. Risk Factors</div><p>Company risks.</p>"
        "<div>Item 9.A. Controls and Procedures</div><p>Control description.</p>"
    )
    for parse in (parse_document, parse_filing_document):
        items = [node["properties"] for node in parse(raw, META)["nodes"] if "Item" in node["labels"]]
        assert [item["itemCode"] for item in items] == ["1", "1A", "9A"]
        assert "Company risks." in items[1]["text"]
        assert "Control description." in items[2]["text"]

    quarterly = document(
        "<h2>Part II - Other Information</h2>"
        "<h3>Item 1.A. Risk Factors</h3><p>Quarterly risks.</p>",
        "10-Q",
    )
    parsed = parse_filing_document(quarterly, replace(META, form_type="10-Q"))
    item = next(node["properties"] for node in parsed["nodes"] if "Item" in node["labels"])
    assert (item["partCode"], item["itemCode"]) == ("II", "1A")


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


def test_filing_period_accepts_a_line_break_before_the_inline_date_comma():
    raw = document("<h2>Item 1. Business</h2><p>Reported activity.</p>").replace(
        b"December 31, 2025", b"\nJuly 31\n, 2026"
    )
    metadata = replace(META, report_date="2026-07-31")
    parse_filing_document(raw, metadata)
    with pytest.raises(ValueError, match="Metadata does not match source dei:documentperiodenddate"):
        parse_filing_document(raw, replace(metadata, report_date="2026-07-30"))


@pytest.mark.parametrize(
    ("source_date", "report_date"),
    [
        (b"Sept. 30, 2026", "2026-09-30"),
        (b"Sept 30, 2026", "2026-09-30"),
        (b"30 Sept. 2026", "2026-09-30"),
        (b"Nov. 4, 2026", "2026-11-04"),
        (b"4 NOV. 2026", "2026-11-04"),
        (b"Jan. 7, 2026", "2026-01-07"),
        (b"September14,2026", "2026-09-14"),
        (b"Sept.14,2026", "2026-09-14"),
        (b"May, 28, 2026", "2026-05-28"),
        (b"Sept.,14,2026", "2026-09-14"),
        (b"April 29 2026", "2026-04-29"),
        (b"Apr. 29 2026", "2026-04-29"),
        (b"March 31. 2025", "2025-03-31"),
        (b"Mar. 31. 2025", "2025-03-31"),
    ],
)
def test_filing_period_accepts_english_date_variations_without_relaxing_identity(
    source_date,
    report_date,
):
    raw = document(
        "<h2>Part I - Financial Information</h2><h3>Item 1. Financial Statements</h3>"
        "<p>Reported activity.</p>", "10-Q",
    ).replace(b"December 31, 2025", source_date)
    metadata = replace(META, form_type="10-Q", report_date=report_date)
    parse_filing_document(raw, metadata)
    with pytest.raises(ValueError, match="Metadata does not match source dei:documentperiodenddate"):
        parse_filing_document(raw, replace(metadata, report_date=META.report_date))


def test_filing_period_leaves_dotted_numeric_date_uninterpreted():
    assert normalize_filing_date("03.31.2025") == "03.31.2025"


def test_access_newswire_original_requires_exact_source_and_metadata(monkeypatch):
    meta = FilingMetadata(
        "0000843006", "ACCESS Newswire Inc.", "ACCS", "0000843006-25-000018",
        "2025-05-13", "2025-05-09",
        "https://www.sec.gov/Archives/edgar/data/843006/000084300625000018/accs_8k.htm", "8-K",
    )
    raw = (
        b'<html><body><h1>FORM <font name="dei:DocumentType">8-K</font></h1>'
        b'<p>Date of Report (Date of earliest event reported): '
        b'<font name="dei:DocumentPeriodEndDate">May 13, 2025</font></p>'
        b'<h2>Item 2.02 Results of Operations and Financial Condition</h2>'
        b'<p>Results announced.</p></body></html>'
    )
    digest = sha256(raw).hexdigest()
    key = (meta.cik, meta.accession_no, meta.source_url, meta.form_type, meta.report_date, meta.filing_date)
    monkeypatch.setitem(document_structure._PINNED_SOURCE_PERIOD_DATES, key, (digest, "2025-05-13"))
    graph = parse_filing_document(raw, meta)
    filing = graph["nodes"][1]["properties"]
    assert filing["sourceHash"] == digest
    assert filing["reportDate"] == "2025-05-09"
    assert "May 13, 2025" in graph["nodes"][2]["properties"]["text"]

    for altered, metadata in (
        (raw + b"\n", meta),
        (raw, replace(meta, report_date="2025-05-08")),
        (raw, replace(meta, filing_date="2025-05-14")),
        (raw, replace(meta, source_url=meta.source_url.replace("accs_8k.htm", "other.htm"))),
        (raw, replace(meta, accession_no="0000843006-25-000019")),
        (raw, replace(meta, form_type="8-K/A")),
        (raw, replace(meta, cik="0000843007")),
    ):
        with pytest.raises(ValueError, match="Metadata does not match source dei:documentperiodenddate"):
            parse_filing_document(altered, metadata)

    for altered, field in (
        (raw.replace(b"May 13, 2025", b"May 12, 2025"), "documentperiodenddate"),
        (raw.replace(b">8-K</font>", b">10-Q</font>"), "documenttype"),
        (raw.replace(b"<body>", b'<body><font name="dei:EntityCentralIndexKey">0000843007</font>'),
         "entitycentralindexkey"),
    ):
        monkeypatch.setitem(
            document_structure._PINNED_SOURCE_PERIOD_DATES, key, (sha256(altered).hexdigest(), "2025-05-13")
        )
        with pytest.raises(ValueError, match=f"Metadata does not match source dei:{field}"):
            parse_filing_document(altered, meta)


def test_westwood_original_requires_exact_source_and_metadata(monkeypatch):
    meta = FilingMetadata(
        "0001165002", "WESTWOOD HOLDINGS GROUP INC", "WHG", "0001165002-25-000026",
        "2025-03-06", "2025-03-05",
        "https://www.sec.gov/Archives/edgar/data/1165002/000116500225000026/whg-20250306.htm", "8-K",
    )
    raw = document(
        "<h1>FORM 8-K</h1><p>Date of Report (Date of earliest event reported): March 5, 2025</p>"
        "<h2>Item 5.02 Appointment of Directors</h2><p>Directors were appointed on March 5, 2025.</p>",
        "8-K",
    ).replace(b"0001834584", b"0001165002").replace(b"December 31, 2025", b"3/6/2025")
    key = (meta.cik, meta.accession_no, meta.source_url, meta.form_type, meta.report_date, meta.filing_date)
    digest = sha256(raw).hexdigest()
    monkeypatch.setitem(document_structure._PINNED_SOURCE_PERIOD_DATES, key, (digest, "2025-03-06"))
    graph = parse_filing_document(raw, meta)
    assert graph["nodes"][1]["properties"]["sourceHash"] == digest
    assert graph["nodes"][1]["properties"]["reportDate"] == "2025-03-05"
    assert "March 5, 2025" in graph["nodes"][2]["properties"]["text"]

    mismatch = "Metadata does not match source dei:documentperiodenddate"
    for altered, metadata in (
        (raw + b"\n", meta),
        (raw, replace(meta, source_url=meta.source_url.replace("whg-20250306.htm", "other.htm"))),
        (raw, replace(meta, report_date="2025-03-04")),
        (raw, replace(meta, filing_date="2025-03-07")),
    ):
        with pytest.raises(ValueError, match=mismatch):
            parse_filing_document(altered, metadata)
    altered = raw.replace(b"3/6/2025", b"3/7/2025")
    monkeypatch.setitem(
        document_structure._PINNED_SOURCE_PERIOD_DATES, key, (sha256(altered).hexdigest(), "2025-03-06")
    )
    with pytest.raises(ValueError, match=mismatch):
        parse_filing_document(altered, meta)


def test_bgsf_original_pins_same_cover_and_signature_tag_dates(monkeypatch):
    meta = FilingMetadata(
        "0001474903", "BGSF, INC.", "BGSF", "0001474903-24-000087",
        "2024-11-07", "2024-11-05",
        "https://www.sec.gov/Archives/edgar/data/1474903/000147490324000087/bgsf-20241106.htm", "8-K",
    )
    tagged_date = (
        b'<ix:nonnumeric name="dei:DocumentPeriodEndDate" contextref="c-2">'
        b'November 6, 2024</ix:nonnumeric>'
    )
    raw = document(
        "<h1>FORM 8-K</h1><p>Date of Report (Date of earliest event reported): COVER_DATE</p>"
        "<h2>Item 2.02 Results of Operations and Financial Condition</h2><p>Results announced.</p>"
        "<h2>SIGNATURES</h2><table><tr><td>Date:</td><td>SIGNATURE_DATE</td><td>/s/ CFO</td></tr></table>",
        "8-K",
    ).replace(
        b'<ix:nonNumeric name="dei:DocumentPeriodEndDate">December 31, 2025</ix:nonNumeric>', b"",
    ).replace(b"0001834584", b"0001474903").replace(
        b"COVER_DATE", tagged_date,
    ).replace(b"SIGNATURE_DATE", tagged_date)
    key = (meta.cik, meta.accession_no, meta.source_url, meta.form_type, meta.report_date, meta.filing_date)
    _, expected_tagged_date = document_structure._PINNED_SOURCE_PERIOD_DATES[key]
    digest = sha256(raw).hexdigest()
    monkeypatch.setitem(document_structure._PINNED_SOURCE_PERIOD_DATES, key, (digest, expected_tagged_date))
    graph = parse_filing_document(raw, meta)
    assert graph["nodes"][1]["properties"]["sourceHash"] == digest
    assert graph["nodes"][1]["properties"]["reportDate"] == "2024-11-05"
    assert "November 6, 2024" in graph["nodes"][2]["properties"]["text"]

    mismatch = "Metadata does not match source dei:documentperiodenddate"
    for altered, metadata in (
        (raw + b"\n", meta),
        (raw, replace(meta, report_date="2024-11-04")),
        (raw, replace(meta, source_url=meta.source_url.replace("bgsf-20241106.htm", "other.htm"))),
    ):
        with pytest.raises(ValueError, match=mismatch):
            parse_filing_document(altered, metadata)
    altered = raw.replace(b"November 6, 2024", b"November 7, 2024", 1)
    monkeypatch.setitem(
        document_structure._PINNED_SOURCE_PERIOD_DATES, key, (sha256(altered).hexdigest(), expected_tagged_date)
    )
    with pytest.raises(ValueError, match=mismatch):
        parse_filing_document(altered, meta)


def test_pinned_joint_original_date_applies_only_to_union_electric(monkeypatch):
    union = FilingMetadata(
        "0000100826", "UNION ELECTRIC CO", "UELMO", "0001104659-25-019378",
        "2025-03-03", "2025-02-26",
        "https://www.sec.gov/Archives/edgar/data/100826/000110465925019378/tm257977d1_8k.htm", "8-K",
    )
    ameren = replace(
        union, cik="0001002910", name="AMEREN CORP", ticker="AEE",
        source_url=union.source_url.replace("/100826/", "/1002910/"),
    )
    raw = (
        b'<html><body><ix:header><ix:hidden>'
        b'<ix:nonnumeric name="dei:EntityCentralIndexKey" contextref="ameren">0001002910</ix:nonnumeric>'
        b'<ix:nonnumeric name="dei:EntityCentralIndexKey" contextref="union">0000100826</ix:nonnumeric>'
        b'<ix:nonnumeric name="dei:DocumentType" contextref="union">8-K</ix:nonnumeric>'
        b'<ix:nonnumeric name="dei:DocumentPeriodEndDate" contextref="union">2025-02-27</ix:nonnumeric>'
        b'</ix:hidden></ix:header>'
        b'<h1>FORM <ix:nonnumeric name="dei:DocumentType" contextref="ameren">8-K</ix:nonnumeric></h1>'
        b'<p>Date of Report (Date of earliest event reported): '
        b'<ix:nonnumeric name="dei:DocumentPeriodEndDate" contextref="ameren">February 26, 2025</ix:nonnumeric></p>'
        b'<h2>Item 8.01 Other Events</h2><p>The registrants reached an agreement.</p></body></html>'
    )
    key = (union.cik, union.accession_no, union.source_url, union.form_type, union.report_date, union.filing_date)
    digest = sha256(raw).hexdigest()
    monkeypatch.setitem(document_structure._PINNED_SOURCE_PERIOD_DATES, key, (digest, "2025-02-27"))
    for filer, source in ((union, raw), (ameren, raw + b"\n")):
        graph = parse_filing_document(source, filer)
        assert graph["nodes"][0]["properties"]["cik"] == filer.cik
        assert graph["nodes"][1]["properties"]["sourceHash"] == sha256(source).hexdigest()
        assert graph["nodes"][1]["properties"]["reportDate"] == "2025-02-26"
    for altered, metadata in (
        (raw + b"\n", union),
        (raw, replace(union, source_url=ameren.source_url)),
        (raw, replace(union, report_date="2025-02-25")),
    ):
        with pytest.raises(ValueError, match="Metadata does not match source dei:documentperiodenddate"):
            parse_filing_document(altered, metadata)
    altered = raw.replace(b"2025-02-27</ix:nonnumeric>", b"2025-02-28</ix:nonnumeric>")
    monkeypatch.setitem(
        document_structure._PINNED_SOURCE_PERIOD_DATES, key, (sha256(altered).hexdigest(), "2025-02-27")
    )
    with pytest.raises(ValueError, match="Metadata does not match source dei:documentperiodenddate"):
        parse_filing_document(altered, union)


@pytest.mark.parametrize(
    ("accession", "filename", "report_date", "filing_date"),
    [
        ("0000950170-25-062853", "eqr-20250501.htm", "2025-05-01", "2025-05-02"),
        ("0001193125-24-281281", "d865931d8k.htm", "2024-12-12", "2024-12-18"),
        ("0000950170-24-105173", "eqr-20240909.htm", "2024-09-09", "2024-09-10"),
        ("0000950170-24-033530", "eqr-20240319.htm", "2024-03-19", "2024-03-19"),
    ],
)
def test_erp_original_recognizes_sec_index_cik_only_for_the_pinned_legal_entity(
    monkeypatch, accession, filename, report_date, filing_date,
):
    meta = FilingMetadata(
        "0000931182", "ERP OPERATING LTD PARTNERSHIP", "VRMK", accession,
        filing_date, report_date,
        f"https://www.sec.gov/Archives/edgar/data/931182/{accession.replace('-', '')}/{filename}",
        "8-K", file_number="000-24920",
    )
    key = (meta.cik, meta.accession_no, meta.source_url, meta.form_type, meta.report_date, meta.filing_date)
    _, lead, member = document_structure._PINNED_ERP_ORIGINALS[key]
    raw = (
        '<html><body><ix:header><ix:hidden>'
        f'<ix:nonnumeric name="dei:EntityCentralIndexKey" contextref="{lead}">0000906107</ix:nonnumeric>'
        f'<ix:nonnumeric name="dei:EntityCentralIndexKey" contextref="{member}">0001364169</ix:nonnumeric>'
        '</ix:hidden><ix:resources>'
        f'<xbrli:context id="{member}"><xbrli:entity>'
        '<xbrli:identifier scheme="http://www.sec.gov/CIK">0000906107</xbrli:identifier>'
        '<xbrli:segment><xbrldi:explicitmember dimension="dei:LegalEntityAxis">'
        'eqr:ErpOperatingLimitedPartnershipMember</xbrldi:explicitmember></xbrli:segment>'
        '</xbrli:entity></xbrli:context></ix:resources></ix:header>'
        f'<h1>FORM <ix:nonnumeric name="dei:DocumentType" contextref="{lead}">8-K</ix:nonnumeric></h1>'
        f'<ix:nonnumeric name="dei:DocumentPeriodEndDate" contextref="{lead}">{report_date}</ix:nonnumeric>'
        f'<ix:nonnumeric name="dei:EntityRegistrantName" contextref="{member}">'
        'ERP OPERATING LIMITED PARTNERSHIP</ix:nonnumeric>'
        f'<ix:nonnumeric name="dei:EntityFileNumber" contextref="{member}">0-24920</ix:nonnumeric>'
        '<h2>Item 8.01 Other Events</h2><p>Notes issued.</p></body></html>'
    ).encode()
    digest = sha256(raw).hexdigest()
    monkeypatch.setitem(document_structure._PINNED_ERP_ORIGINALS, key, (digest, lead, member))
    graph = parse_filing_document(raw, meta)
    assert graph["nodes"][0]["properties"]["cik"] == "0000931182"
    assert graph["nodes"][1]["properties"]["sourceHash"] == digest
    assert graph["nodes"][1]["properties"]["reportDate"] == report_date
    for altered, metadata in (
        (raw + b"\n", meta),
        (raw, replace(meta, cik="0000931183")),
        (raw, replace(meta, source_url=meta.source_url.replace(filename, "other.htm"))),
        (raw, replace(meta, accession_no="0000950170-25-062854")),
        (raw, replace(meta, file_number="000-24921")),
        (raw, replace(meta, report_date="2025-05-02")),
        (raw, replace(meta, filing_date="2025-05-03")),
        (raw, replace(meta, form_type="8-K/A")),
    ):
        with pytest.raises(ValueError, match="Metadata does not match source dei:entitycentralindexkey"):
            parse_filing_document(altered, metadata)

    for altered, field in (
        (raw.replace(b"0001364169", b"0001364170"), "entitycentralindexkey"),
        (raw.replace(b"0000906107</xbrli:identifier>", b"0000906108</xbrli:identifier>"), "entitycentralindexkey"),
        (raw.replace(b"ErpOperatingLimitedPartnershipMember", b"WrongEntityMember"), "entitycentralindexkey"),
        (raw.replace(b"ERP OPERATING LIMITED PARTNERSHIP", b"OTHER PARTNERSHIP"), "entitycentralindexkey"),
        (raw.replace(b"0-24920", b"0-24921"), "entitycentralindexkey"),
        (raw.replace(f">{report_date}<".encode(), b">2025-05-03<"), "documentperiodenddate"),
        (raw.replace(b">8-K</ix:nonnumeric>", b">10-Q</ix:nonnumeric>"), "documenttype"),
    ):
        monkeypatch.setitem(document_structure._PINNED_ERP_ORIGINALS, key, (sha256(altered).hexdigest(), lead, member))
        with pytest.raises(ValueError, match=f"Metadata does not match source dei:{field}"):
            parse_filing_document(altered, meta)


def test_spire_joint_original_accepts_sec_index_cik_only_for_exact_bytes(monkeypatch):
    meta = FilingMetadata(
        "0001126956", "SPIRE INC", "SR", "0001193125-24-199521",
        "2024-08-13", "2024-08-13",
        "https://www.sec.gov/Archives/edgar/data/1126956/000119312524199521/d845150d8k.htm",
        "8-K", file_number="001-16681",
    )
    raw = document(
        '<h1>FORM 8-K</h1><p>Date of Report: August 13, 2024</p>'
        '<ix:nonnumeric name="dei:EntityFileNumber" contextref="P08_13_2024To08_13_2024">'
        '1-16681</ix:nonnumeric>'
        '<h2>Item 8.01 Other Events</h2><p>The registrants made an announcement.</p>',
        "8-K",
    ).replace(b"0001834584", b"0000057183").replace(b"December 31, 2025", b"August 13, 2024")
    raw = raw.replace(b"<ix:nonNumeric name=", b'<ix:nonNumeric contextref="P08_13_2024To08_13_2024" name=')
    digest = sha256(raw).hexdigest()
    monkeypatch.setattr(document_structure, "_SPIRE_ORIGINAL_SHA256", digest)
    graph = parse_filing_document(raw, meta)
    assert graph["nodes"][0]["properties"]["cik"] == "0001126956"
    assert graph["nodes"][1]["properties"]["sourceHash"] == digest
    assert graph["nodes"][1]["properties"]["reportDate"] == "2024-08-13"

    for changed, metadata in (
        (raw + b"\n", meta),
        (raw, replace(meta, file_number="001-01822")),
        (raw, replace(meta, source_url=meta.source_url.replace("/1126956/", "/57183/"))),
    ):
        with pytest.raises(ValueError, match="Metadata does not match source dei:entitycentralindexkey"):
            parse_filing_document(changed, metadata)
    for changed, field in (
        (raw.replace(b"0000057183", b"0000057184"), "entitycentralindexkey"),
        (raw.replace(b">8-K</ix:nonNumeric>", b">10-Q</ix:nonNumeric>"), "documenttype"),
        (raw.replace(b">August 13, 2024</ix:nonNumeric>", b">August 12, 2024</ix:nonNumeric>"),
         "documentperiodenddate"),
    ):
        monkeypatch.setattr(document_structure, "_SPIRE_ORIGINAL_SHA256", sha256(changed).hexdigest())
        with pytest.raises(ValueError, match=f"Metadata does not match source dei:{field}"):
            parse_filing_document(changed, meta)


@pytest.mark.parametrize("source_date", [b"November 5th, 2026", b"5th November 2026"])
def test_filing_period_accepts_english_ordinal_without_relaxing_identity(source_date):
    raw = document(
        "<h2>Item 2.02 Results of Operations and Financial Condition</h2>"
        "<p>Reported activity.</p>",
        "8-K",
    ).replace(b"December 31, 2025", source_date)
    metadata = replace(META, form_type="8-K", report_date="2026-11-05")
    parse_filing_document(raw, metadata)
    with pytest.raises(
        ValueError, match="Metadata does not match source dei:documentperiodenddate"
    ):
        parse_filing_document(raw, replace(metadata, report_date="2026-11-04"))


@pytest.mark.parametrize("form", ["8-K", "8-K/A", "10-Q"])
def test_edgar_filing_day_and_current_report_event_date_are_distinct(form):
    raw = document("<h2>Item 5.02 Departure of Directors</h2><p>Event.</p>", form)
    meta = replace(
        META,
        form_type=form,
        filing_date="2026-01-02",
        report_date="2026-01-02",
        source_url="https://www.sec.gov/Archives/edgar/data/1834584/000183458426000024/report.htm",
    )
    mismatch = "Metadata does not match source dei:documentperiodenddate"
    if form == "10-Q":
        with pytest.raises(ValueError, match=mismatch):
            parse_filing_document(raw, meta)
        return
    result = parse_filing_document(raw, meta)
    assert result["nodes"][1]["properties"]["reportDate"] == "2026-01-02"
    for incorrect in (
        replace(meta, report_date="2026-01-01"),
        replace(meta, filing_date="2025-12-30", report_date="2025-12-30"),
        replace(meta, source_url=meta.source_url.replace("26000024", "26000025")),
    ):
        with pytest.raises(ValueError, match=mismatch):
            parse_filing_document(raw, incorrect)
    missing_issuer = raw.replace(b"dei:EntityCentralIndexKey", b"dei:Other")
    with pytest.raises(ValueError, match=mismatch):
        parse_filing_document(missing_issuer, meta)


def test_earnings_current_report_can_use_prior_period_in_edgar_metadata():
    raw = document(
        "<h1>FORM 8-K</h1><p>Date of Report (Date of earliest event reported): February 24, 2026</p>"
        "<h2>Item 2.02 Results of Operations and Financial Condition</h2>"
        "<p>The issuer announced earnings for the quarter and full year ended December 31, 2025.</p>"
        "<h2>Item 9.01 Financial Statements and Exhibits</h2><p>Exhibit 99.1</p>",
        "8-K",
    ).replace(b">December 31, 2025</ix:nonNumeric>", b">February 24, 2026</ix:nonNumeric>")
    meta = replace(
        META, form_type="8-K", filing_date="2026-02-24", report_date="2025-12-31",
        source_url="https://www.sec.gov/Archives/edgar/data/1834584/000183458426000024/report.htm",
    )
    filing = parse_filing_document(raw, meta)["nodes"][1]["properties"]
    assert filing["reportDate"] == "2025-12-31"
    for altered, metadata in (
        (raw, replace(meta, report_date="2025-12-30")),
        (raw, replace(meta, source_url=meta.source_url.replace("26000024", "26000025"))),
        (raw.replace(b"Item 2.02", b"Item 8.01"), meta),
        (raw.replace(b"<p>The issuer announced", b"<p hidden>The issuer announced"), meta),
        (raw.replace(b"reported): February 24", b"reported): February 23"), meta),
    ):
        with pytest.raises(ValueError, match="Metadata does not match source dei:documentperiodenddate"):
            parse_filing_document(altered, metadata)


@pytest.mark.parametrize("form", ["8-K", "8-K/A"])
def test_current_report_can_use_period_from_its_own_date_tag_context(form):
    context = (
        b'<xbrli:context id="report"><xbrli:entity>'
        b'<xbrli:identifier scheme="http://www.sec.gov/CIK">0001834584</xbrli:identifier>'
        b'</xbrli:entity><xbrli:period><xbrli:startDate>2026-09-14</xbrli:startDate>'
        b'<xbrli:endDate>2026-09-14</xbrli:endDate></xbrli:period></xbrli:context>'
    )
    raw = document(
        f"<h1>FORM {form}</h1>"
        "<p>Date of Report (Date of earliest event reported): September 28, 2026</p>"
        "<h2>Item 8.01 Other Events</h2><p>The issuer disclosed securities sales.</p>", form
    ).replace(
        b'name="dei:DocumentPeriodEndDate">December 31, 2025',
        b'name="dei:DocumentPeriodEndDate" contextRef="report">September 28, 2026',
    ).replace(b"</ix:hidden></ix:header>", b"</ix:hidden><ix:resources>" + context + b"</ix:resources></ix:header>")
    meta = replace(
        META, form_type=form, filing_date="2026-09-28", report_date="2026-09-14",
        source_url="https://www.sec.gov/Archives/edgar/data/1834584/000183458426000024/report.htm",
    )
    result = parse_filing_document(raw, meta)
    assert result["nodes"][1]["properties"]["reportDate"] == "2026-09-14"
    delayed = replace(meta, filing_date="2026-09-29", accepted_at="2026-09-29T12:00:17Z")
    result = parse_filing_document(raw, delayed)
    assert result["nodes"][1]["properties"]["reportDate"] == "2026-09-14"

    for altered, metadata in (
        (raw, replace(meta, report_date="2026-09-13")),
        (raw, replace(meta, filing_date="2026-09-29")),
        (raw, replace(delayed, accepted_at="2026-09-29T01:00:00Z")),
        (raw.replace(b'contextRef="report"', b'contextRef="wrong"'), delayed),
        (raw, replace(meta, source_url=meta.source_url.replace("26000024", "26000025"))),
        (raw.replace(b'contextRef="report"', b'contextRef="wrong"'), meta),
        (raw.replace(b"</xbrli:identifier>", b"</xbrli:identifier><xbrli:segment/>"), meta),
        (raw.replace(b"0001834584</xbrli:identifier>", b"0001834585</xbrli:identifier>"), meta),
        (raw.replace(b"2026-09-14</xbrli:endDate>", b"2026-09-15</xbrli:endDate>"), meta),
        (raw.replace(b"reported): September 28", b"reported): September 27"), meta),
        (raw.replace(context, context + context), meta),
    ):
        with pytest.raises(ValueError, match="Metadata does not match source dei:documentperiodenddate"):
            parse_filing_document(altered, metadata)


def test_current_report_uses_eastern_acceptance_day_when_edgar_dates_it_later():
    raw = document(
        "<h1>FORM 8-K</h1><p>Date of Report (Date of earliest event reported): December 10, 2025</p>"
        "<h2>Item 5.03 Bylaws</h2><p>The board amended the bylaws.</p>", "8-K"
    ).replace(b">December 31, 2025</ix:nonNumeric>", b">December 10, 2025</ix:nonNumeric>")
    meta = replace(
        META, form_type="8-K", filing_date="2025-12-12", report_date="2025-12-11",
        source_url="https://www.sec.gov/Archives/edgar/data/1834584/000183458426000024/report.htm",
        accepted_at="2025-12-12T01:30:00Z",
    )
    assert parse_filing_document(raw, meta)["nodes"][1]["properties"]["reportDate"] == "2025-12-11"
    for value in (None, "2025-12-12T01:30:00", "2025-12-11T22:30:00Z", "2025-12-13T01:30:00Z"):
        with pytest.raises(ValueError, match="Metadata does not match source dei:documentperiodenddate"):
            parse_filing_document(raw, replace(meta, accepted_at=value))
    with pytest.raises(ValueError, match="Metadata does not match source dei:documentperiodenddate"):
        parse_filing_document(raw.replace(b"reported): December 10", b"reported): December 9"), meta)


def test_current_report_cover_date_before_label_supports_late_acceptance():
    raw = document(
        "<h1>FORM 8-K</h1><p>July 29, 2025</p>"
        "<p>Date of report (Date of earliest event reported)</p>"
        "<h2>Item 5.07 Shareholder Vote</h2><p>The company held its annual meeting.</p>",
        "8-K",
    ).replace(b">December 31, 2025</ix:nonNumeric>", b">July 29, 2025</ix:nonNumeric>")
    meta = replace(
        META, form_type="8-K", filing_date="2025-08-05", report_date="2025-08-04",
        source_url="https://www.sec.gov/Archives/edgar/data/1834584/000183458426000024/report.htm",
        accepted_at="2025-08-04T21:34:45Z",
    )
    assert parse_filing_document(raw, meta)["nodes"][1]["properties"]["reportDate"] == "2025-08-04"
    for altered, metadata in (
        (raw, replace(meta, accepted_at="2025-08-04T21:30:00Z")),
        (raw.replace(b"<p>July 29, 2025", b"<p>July 28, 2025"), meta),
        (raw.replace(b"earliest event reported)</p>", b"earliest event reported): July 30, 2025</p>"), meta),
    ):
        with pytest.raises(ValueError, match="Metadata does not match source dei:documentperiodenddate"):
            parse_filing_document(altered, metadata)


def test_current_report_accepts_tagged_cover_and_trailing_signature_dates():
    def context(ref: str, day: str) -> str:
        return (
            f'<xbrli:context id="{ref}"><xbrli:entity>'
            '<xbrli:identifier scheme="http://www.sec.gov/CIK">0001834584</xbrli:identifier>'
            f'</xbrli:entity><xbrli:period><xbrli:startDate>{day}</xbrli:startDate>'
            f'<xbrli:endDate>{day}</xbrli:endDate></xbrli:period></xbrli:context>'
        )

    resources = context("event", "2025-06-13") + context("signature", "2025-06-20")
    raw = document(
        '<h1>FORM 8-K</h1><p>Date of Report (Date of earliest event reported): '
        '<ix:nonNumeric name="dei:DocumentPeriodEndDate" contextRef="event">June 13, 2025</ix:nonNumeric></p>'
        '<h2>Item 1.01 Entry into a Material Definitive Agreement</h2><p>Agreement.</p>'
        '<h2>SIGNATURES</h2><div><table><tr><td>Date:</td><td>'
        '<ix:nonNumeric name="dei:DocumentPeriodEndDate" contextRef="signature">June 20, 2025</ix:nonNumeric>'
        '</td><td>/s/ CFO</td></tr></table></div>',
        "8-K",
    ).replace(
        b'<ix:nonNumeric name="dei:DocumentPeriodEndDate">December 31, 2025</ix:nonNumeric>', b"",
    ).replace(
        b"</ix:hidden></ix:header>",
        b"</ix:hidden><ix:resources>" + resources.encode() + b"</ix:resources></ix:header>",
    )
    meta = replace(
        META, form_type="8-K", filing_date="2025-06-23", report_date="2025-06-20",
        accepted_at="2025-06-20T23:32:49Z",
        source_url="https://www.sec.gov/Archives/edgar/data/1834584/000183458426000024/report.htm",
    )
    assert parse_filing_document(raw, meta)["nodes"][1]["properties"]["reportDate"] == "2025-06-20"
    for altered, metadata in (
        (raw, replace(meta, accepted_at="2025-06-20T21:30:00Z")),
        (raw, replace(meta, source_url=meta.source_url.replace("26000024", "26000025"))),
        (raw.replace(b"0001834584</xbrli:identifier>", b"0001834585</xbrli:identifier>"), meta),
        (raw.replace(b"</xbrli:entity>", b"<xbrli:segment/></xbrli:entity>"), meta),
        (raw.replace(b"2025-06-20</xbrli:startDate>", b"2025-06-19</xbrli:startDate>"), meta),
        (raw.replace(b">SIGNATURES<", b">Exhibits<"), meta),
        (raw.replace(b"<div><table>", b"<div hidden><table>"), meta),
        (raw.replace(b"</body>", b"<h2>Item 9.01 Exhibits</h2></body>"), meta),
        (raw.replace(b"/s/ CFO", b"Chief Financial Officer"), meta),
    ):
        with pytest.raises(ValueError, match="Metadata does not match source dei:documentperiodenddate"):
            parse_filing_document(altered, metadata)


@pytest.mark.parametrize("form", ["8-K", "8-K/A", "10-Q"])
def test_current_report_can_span_event_and_period_end_in_the_date_tag_context(form):
    context = (
        b'<xbrli:context id="report"><xbrli:entity>'
        b'<xbrli:identifier scheme="http://www.sec.gov/CIK">0001834584</xbrli:identifier>'
        b'</xbrli:entity><xbrli:period><xbrli:startDate>2025-12-30</xbrli:startDate>'
        b'<xbrli:endDate>2025-12-31</xbrli:endDate></xbrli:period></xbrli:context>'
    )
    raw = document(
        f"<h1>FORM {form}</h1>"
        "<p>Date of Report (Date of earliest event reported): December 30, 2025</p>"
        "<h2>Item 1.01 Entry into a Material Definitive Agreement</h2><p>Agreement.</p>", form,
    ).replace(
        b'name="dei:DocumentPeriodEndDate">December 31, 2025',
        b'name="dei:DocumentPeriodEndDate" contextRef="report">December 30, 2025',
    ).replace(b"</ix:hidden></ix:header>", b"</ix:hidden><ix:resources>" + context + b"</ix:resources></ix:header>")
    meta = replace(
        META, form_type=form, filing_date="2026-01-05", report_date="2025-12-31",
        accepted_at="2026-01-05T12:31:00Z",
        source_url="https://www.sec.gov/Archives/edgar/data/1834584/000183458426000024/report.htm",
    )
    mismatch = "Metadata does not match source dei:documentperiodenddate"
    if form == "10-Q":
        with pytest.raises(ValueError, match=mismatch):
            parse_filing_document(raw, meta)
        return
    assert parse_filing_document(raw, meta)["nodes"][1]["properties"]["reportDate"] == "2025-12-31"
    for altered, metadata in (
        (raw, replace(meta, accepted_at=None)),
        (raw, replace(meta, accepted_at="2026-01-05T01:31:00Z")),
        (raw.replace(b"reported): December 30", b"reported): December 29"), meta),
        (raw.replace(b"2025-12-30</xbrli:startDate>", b"2025-12-29</xbrli:startDate>"), meta),
        (raw.replace(b"2025-12-31</xbrli:endDate>", b"2025-12-30</xbrli:endDate>"), meta),
        (raw.replace(b"0001834584</xbrli:identifier>", b"0001834585</xbrli:identifier>"), meta),
    ):
        with pytest.raises(ValueError, match=mismatch):
            parse_filing_document(altered, metadata)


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


@pytest.mark.parametrize(
    ("stored_name", "tagged_name"),
    [
        ("Coupang", b"Coupang"),
        ("PACIFIC GAS & ELECTRIC Co", b"Pacific Gas and Electric Company"),
        ("Pacific Gas and Electric Company", b"PACIFIC GAS &amp; ELECTRIC Co."),
    ],
)
def test_named_joint_registrant_requires_its_sec_archive_and_legal_context(stored_name, tagged_name):
    raw = b"""<html><body><ix:header><ix:hidden>
      <ix:nonnumeric name="dei:EntityCentralIndexKey" contextRef="lead">0000815097</ix:nonnumeric>
      <ix:nonnumeric name="dei:EntityRegistrantName" contextRef="co-filer">Coupang</ix:nonnumeric>
      <ix:nonnumeric name="dei:DocumentType" contextRef="lead">8-K</ix:nonnumeric>
      <ix:nonnumeric name="dei:DocumentPeriodEndDate" contextRef="lead">2025-12-31</ix:nonnumeric>
    </ix:hidden><ix:resources>
      <xbrli:context id="co-filer"><xbrli:entity>
        <xbrli:identifier scheme="http://www.sec.gov/CIK">0000815097</xbrli:identifier>
        <xbrli:segment><xbrldi:explicitmember dimension="dei:LegalEntityAxis">test:CoupangMember</xbrldi:explicitmember></xbrli:segment>
      </xbrli:entity></xbrli:context>
    </ix:resources></ix:header><h2>Item 8.01. Other Events</h2><p>Joint registrant event.</p></body></html>""".replace(
        b">Coupang</ix:nonnumeric>", b">" + tagged_name + b"</ix:nonnumeric>"
    )
    metadata = replace(
        META, form_type="8-K", name=stored_name,
        source_url=f"https://www.sec.gov/Archives/edgar/data/{int(META.cik)}/{META.accession_no.replace('-', '')}/joint.htm",
    )
    assert parse_filing_document(raw, metadata)["nodes"][0]["properties"]["cik"] == META.cik
    for rejected in (
        replace(metadata, name="Different registrant"),
        replace(metadata, name="Pacific Gas and Electric LLC"),
        replace(metadata, source_url=metadata.source_url.replace("1834584", "815097", 1)),
        replace(metadata, accession_no="0001834584-26-000025"),
        replace(metadata, source_url=metadata.source_url.replace("www.sec.gov", "sec.gov.invalid")),
    ):
        with pytest.raises(ValueError, match="dei:entitycentralindexkey"):
            parse_filing_document(raw, rejected)
    with pytest.raises(ValueError, match="dei:entitycentralindexkey"):
        parse_filing_document(raw.replace(b"dei:LegalEntityAxis", b"dei:OtherAxis"), metadata)
    conflicting_cik = raw.replace(
        b"</ix:hidden>",
        b'<ix:nonnumeric name="dei:EntityCentralIndexKey" contextRef="co-filer">0000815097</ix:nonnumeric>'
        b"</ix:hidden>",
    )
    with pytest.raises(ValueError, match="dei:entitycentralindexkey"):
        parse_filing_document(conflicting_cik, metadata)
    file_number = b'<ix:nonnumeric name="dei:EntityFileNumber" contextRef="co-filer">1-3672</ix:nonnumeric>'
    corroborated = conflicting_cik.replace(b"</ix:hidden>", file_number + b"</ix:hidden>")
    verified = replace(metadata, file_number="001-03672")
    assert parse_filing_document(corroborated, verified)["nodes"][0]["properties"]["cik"] == META.cik
    for invalid in (
        corroborated.replace(file_number, file_number.replace(b"1-3672", b"1-14756")),
        corroborated.replace(file_number, file_number.replace(b'contextRef="co-filer"', b'contextRef="lead"')),
        corroborated.replace(file_number, file_number * 2),
        corroborated.replace(b"dei:LegalEntityAxis", b"dei:OtherAxis"),
    ):
        with pytest.raises(ValueError, match="dei:entitycentralindexkey"):
            parse_filing_document(invalid, verified)
    with pytest.raises(ValueError, match="dei:documentperiodenddate"):
        parse_filing_document(raw, replace(metadata, report_date="2025-12-30"))


def test_joint_annual_report_expands_company_in_name_with_matching_file_number():
    raw = b"""<html><body><ix:header><ix:hidden>
      <ix:nonnumeric name="dei:EntityCentralIndexKey" contextRef="lead">0001992267</ix:nonnumeric>
      <ix:nonnumeric name="dei:DocumentType" contextRef="lead">10-K</ix:nonnumeric>
      <ix:nonnumeric name="dei:DocumentPeriodEndDate" contextRef="lead">December 31, 2025</ix:nonnumeric>
    </ix:hidden><ix:resources><xbrli:context id="co-filer"><xbrli:entity>
      <xbrli:identifier scheme="http://www.sec.gov/CIK">0001992267</xbrli:identifier>
      <xbrli:segment><xbrldi:explicitmember dimension="dei:LegalEntityAxis">test:RegistrantMember</xbrldi:explicitmember></xbrli:segment>
    </xbrli:entity></xbrli:context></ix:resources></ix:header>
    <p><ix:nonnumeric name="dei:EntityRegistrantName" contextRef="co-filer">Public Service Company of New Mexico</ix:nonnumeric></p>
    <p><ix:nonnumeric name="dei:EntityFileNumber" contextRef="co-filer">001-06986</ix:nonnumeric></p>
    <h2>Item 1. Business</h2><p>Joint registrant annual report.</p></body></html>"""
    metadata = FilingMetadata(
        cik="0000081023", name="PUBLIC SERVICE CO OF NEW MEXICO", ticker="PNMXO",
        accession_no="0001992267-26-000007", filing_date="2026-03-27", report_date="2025-12-31",
        source_url="https://www.sec.gov/Archives/edgar/data/81023/000199226726000007/etbci-20251231.htm",
        file_number="001-06986",
    )
    result = parse_filing_document(raw, metadata)
    assert result["nodes"][0]["properties"]["cik"] == metadata.cik
    for rejected in (
        replace(metadata, file_number=None),
        replace(metadata, file_number="001-06985"),
        replace(metadata, name="PUBLIC SERVICE CO OF ARIZONA"),
    ):
        with pytest.raises(ValueError, match="dei:entitycentralindexkey"):
            parse_filing_document(raw, rejected)


def test_joint_current_report_identifies_untagged_registrant_from_cover_table():
    raw = b"""<html><body><ix:header><ix:hidden>
      <ix:nonnumeric name="dei:EntityCentralIndexKey" contextRef="other">0000815097</ix:nonnumeric>
      <ix:nonnumeric name="dei:EntityRegistrantName" contextRef="other">Partner LP</ix:nonnumeric>
      <ix:nonnumeric name="dei:EntityFileNumber" contextRef="other">000-24407</ix:nonnumeric>
      <ix:nonnumeric name="dei:DocumentType" contextRef="other">8-K</ix:nonnumeric>
      <ix:nonnumeric name="dei:DocumentPeriodEndDate" contextRef="other">2025-12-31</ix:nonnumeric>
    </ix:hidden></ix:header><table>
      <tr><td>(Registrant Trust)</td><td></td><td>001-9106</td></tr>
      <tr><td>(Partner LP)</td><td></td><td>000-24407</td></tr>
      <tr><td>State or Other Jurisdiction</td><td></td><td>(Commission file number)</td></tr>
    </table><h2>Item 8.01. Other Events</h2><p>Joint registrant event.</p></body></html>"""
    metadata = replace(
        META, form_type="8-K", name="Registrant Trust", file_number="001-09106",
        source_url=f"https://www.sec.gov/Archives/edgar/data/{int(META.cik)}/{META.accession_no.replace('-', '')}/joint.htm",
    )
    assert parse_filing_document(raw, metadata)["nodes"][0]["properties"]["cik"] == META.cik
    for invalid in (
        raw.replace(b"<table>", b'<table style="display:none">'),
        raw.replace(b"001-9106", b"001-24407"),
        raw.replace(b"(Partner LP)", b"(Unrelated Partner)"),
        raw.replace(b"Commission file number", b"Arbitrary reference"),
        raw.replace(b"<tr><td>(Registrant Trust)", b"<tr><td>(Registrant Trust)</td><td>001-9106</td></tr><tr><td>(Registrant Trust)"),
    ):
        with pytest.raises(ValueError, match="dei:entitycentralindexkey"):
            parse_filing_document(invalid, metadata)
    with pytest.raises(ValueError, match="dei:entitycentralindexkey"):
        parse_filing_document(raw, replace(metadata, source_url=metadata.source_url.replace("www.sec.gov", "example.com")))
    with pytest.raises(ValueError, match="dei:documentperiodenddate"):
        parse_filing_document(raw, replace(metadata, report_date="2025-12-30"))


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
