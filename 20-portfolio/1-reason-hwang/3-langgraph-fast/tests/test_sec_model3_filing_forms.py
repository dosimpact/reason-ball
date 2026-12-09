import pytest
from lxml import etree

from domains.sec_modeling import model3, model3_selection
from domains.sec_modeling.contracts import ModelingRequest

FORM_TYPES = ("10-K", "10-K/A", "10-Q", "10-Q/A", "8-K", "8-K/A")
SOURCE_URL = "https://www.sec.gov/Archives/edgar/data/320193/000032019326000001/report.htm"


class Store:
    def __init__(self):
        self.writes = []
        self.records = None

    def query(self, _query, **parameters):
        self.writes.append(parameters)

    def save_records(self, generation, filing, stage, records):
        self.records = generation, filing, stage, records


def request_for(form, html):
    return ModelingRequest(
        runId="stage-three",
        executionToken="test",
        cik="0000320193",
        accessionNo="0000320193-26-000001",
        metadata={
            "formType": form,
            "sourceUrl": SOURCE_URL,
            "reportDate": "2026-01-01",
        },
        sourceHtml=html,
    )


@pytest.mark.parametrize("form", FORM_TYPES)
def test_untagged_filing_can_publish_with_explicit_zero_facts(form, monkeypatch):
    def unexpected(*_args):
        pytest.fail("An untagged primary report must not call an XBRL or selection provider")

    monkeypatch.setattr(model3, "parse_xbrl", unexpected)
    monkeypatch.setattr(model3_selection, "select_facts", unexpected)
    store = Store()
    request = request_for(
        form,
        '<html xmlns:ix="http://www.xbrl.org/2013/inlineXBRL">'
        f"<body><h1>FORM {form}</h1><!-- <ix:nonnumeric> -->"
        "<p>Company disclosure without tagging</p></body></html>",
    )
    counts = model3.build_xbrl(request, "test-generation", store)

    assert counts["hasInlineXbrl"] == counts["parsedFacts"] == counts["facts"] == 0
    assert store.records == ("test-generation", request.filing_id, 3, [])
    assert store.writes[0]["form"] == form


def test_legacy_text_report_without_inline_facts_can_be_processed():
    assert model3._filing_facts("FORM 8-K/A\nAmended report.\n", SOURCE_URL) == []


@pytest.mark.parametrize("form", ["10-K/A", "10-Q/A", "8-K/A"])
def test_amendment_number_is_preserved_but_detached_from_document_type(form):
    root = etree.fromstring(f"""
        <html xmlns:ix="http://www.xbrl.org/2013/inlineXBRL"
              xmlns:cover="https://xbrl.sec.gov/dei/2025">
          <body>
            <ix:nonNumeric id="form" name="cover:DocumentType" continuedAt="amendment">
              <span>{form}</span></ix:nonNumeric>
            <ix:continuation id="amendment"><p>(Amendment No. 1)</p></ix:continuation>
          </body>
        </html>""")
    fact, suffix = root[0]
    source_path = model3.source_xpath(fact)
    assert model3._normalize_amendment_document_type(root) == {
        "form": "\n              " + form + "(Amendment No. 1)",
    }
    assert root.xpath(source_path) == [fact]
    assert fact.get("continuedAt") is None
    assert etree.QName(suffix).namespace == "http://www.w3.org/1999/xhtml"
    assert "".join(fact.itertext()).strip() == form
    assert "".join(suffix.itertext()) == "(Amendment No. 1)"


@pytest.mark.parametrize(
    "namespace, form, suffix, extra_attribute, more",
    [
        ("https://example.com/dei/2025", "10-K/A", "(Amendment No. 1)", "", ""),
        ("https://xbrl.sec.gov/dei/2025", "10-K", "(Amendment No. 1)", "", ""),
        ("https://xbrl.sec.gov/dei/2025", "10-K/A", "(Amendment No. 0)", "", ""),
        ("https://xbrl.sec.gov/dei/2025", "10-K/A", "(Amendment No. 1) 10-Q/A", "", ""),
        ("https://xbrl.sec.gov/dei/2025", "10-K/A", "(Amendment No. 1)", 'continuedAt="next"', ""),
        ("https://xbrl.sec.gov/dei/2025", "10-K/A", "(Amendment No. 1)", "", '<span id="amendment"/>'),
    ],
)
def test_other_document_type_continuations_remain_subject_to_schema_validation(
    namespace, form, suffix, extra_attribute, more,
):
    root = etree.fromstring(f"""
        <html xmlns:ix="http://www.xbrl.org/2013/inlineXBRL" xmlns:cover="{namespace}">
          <ix:nonNumeric id="form" name="cover:DocumentType" continuedAt="amendment">{form}</ix:nonNumeric>
          <ix:continuation id="amendment" {extra_attribute}>{suffix}</ix:continuation>
          {more}
        </html>""")
    original = etree.tostring(root)
    assert model3._normalize_amendment_document_type(root) == {}
    assert etree.tostring(root) == original


@pytest.mark.parametrize(
    "form,document_type",
    [(form, form) for form in FORM_TYPES]
    + [(form, form.removesuffix("/A")) for form in FORM_TYPES if form.endswith("/A")],
)
def test_tagged_reports_use_form_and_requested_issuer_identity(
    form, document_type, monkeypatch
):
    def parsed_fact(local_name, value, issuer="320193"):
        namespace = "https://xbrl.sec.gov/dei/2026"
        return {
            "namespaceUri": namespace,
            "conceptQName": f"{{{namespace}}}{local_name}",
            "localName": local_name,
            "normalizedValue": value,
            "context": {"entityIdentifier": issuer},
            "dimensions": [],
            "unit": None,
        }

    def parse(html, url):
        assert "alt:nonNumeric" in html
        assert url == SOURCE_URL
        return [
            parsed_fact("DocumentType", document_type),
            parsed_fact("DocumentPeriodEndDate", "2026-01-01"),
            parsed_fact("DocumentType", "10-D", issuer="320194"),
        ]

    monkeypatch.setattr(model3, "parse_xbrl", parse)
    monkeypatch.setattr(model3_selection, "link_evidence", lambda *_: None)

    def select(candidates, *_args):
        assert {row["context"]["entityIdentifier"] for row in candidates} == {"320193"}
        return []

    monkeypatch.setattr(model3_selection, "select_facts", select)
    request = request_for(
        form,
        '<html xmlns:alt="http://www.xbrl.org/2013/inlineXBRL">'
        "<body><alt:nonNumeric>Tagged</alt:nonNumeric></body></html>",
    )
    store = Store()
    counts = model3.build_xbrl(request, "test-generation", store)

    assert counts["hasInlineXbrl"] == 1
    assert counts["parsedFacts"] == 3
    assert counts["candidateFacts"] == 2
    assert counts["otherIssuerFacts"] == counts["droppedFacts"] == 1
    assert counts["facts"] == 0
    assert store.writes[0]["form"] == form


@pytest.mark.parametrize(
    "concept,provided,expected",
    [
        ("DocumentType", "10-Q", "DocumentType"),
        ("DocumentType", "10-K", "DocumentType"),
        ("DocumentPeriodEndDate", "2026-01-02", "DocumentPeriodEndDate"),
        ("entityIdentifier", "320194", "entity"),
    ],
)
def test_conflicting_tagged_identity_fails(concept, provided, expected):
    def identity_fact(name, value):
        return {
            "context": {"entityIdentifier": provided if concept == "entityIdentifier" else "320193"},
            "namespaceUri": "https://xbrl.sec.gov/dei/2026",
            "localName": name,
            "normalizedValue": provided if concept == name else value,
        }

    facts = [
        identity_fact("DocumentType", "8-K"),
        identity_fact("DocumentPeriodEndDate", "2026-01-01"),
    ]
    with pytest.raises(ValueError, match=expected):
        model3._validate_filing_facts(facts, "0000320193", "8-K/A", "2026-01-01")


def test_current_report_xbrl_accepts_earlier_event_only_for_its_edgar_source():
    facts = [
        {
            "context": {"entityIdentifier": "320193"},
            "namespaceUri": "https://xbrl.sec.gov/dei/2026",
            "localName": concept,
            "normalizedValue": value,
        }
        for concept, value in (
            ("DocumentType", "8-K"),
            ("DocumentPeriodEndDate", "2026-01-01"),
        )
    ]
    metadata = {"filing_date": "2026-01-02", "accession_no": "0000320193-26-000001"}
    assert model3._validate_filing_facts(
        facts, "0000320193", "8-K/A", "2026-01-02", source_url=SOURCE_URL, **metadata
    ) == facts
    with pytest.raises(ValueError, match="DocumentPeriodEndDate"):
        model3._validate_filing_facts(
            facts, "0000320193", "8-K/A", "2026-01-02",
            source_url=SOURCE_URL.replace("/320193/", "/320194/"),
            **metadata,
        )


def test_earnings_current_report_xbrl_accepts_edgar_reporting_period():
    facts = [
        {
            "context": {"entityIdentifier": "320193"},
            "namespaceUri": "https://xbrl.sec.gov/dei/2026",
            "localName": concept,
            "normalizedValue": value,
        }
        for concept, value in (
            ("DocumentType", "8-K"),
            ("DocumentPeriodEndDate", "2026-02-24"),
        )
    ]
    html = (
        "<html><body><h1>FORM 8-K</h1>"
        "<p>Date of Report (Date of earliest event reported): February 24, 2026</p>"
        "<h2>Item 2.02</h2><p>Quarter ended December 31, 2025.</p></body></html>"
    )
    metadata = {"filing_date": "2026-02-24", "accession_no": "0000320193-26-000001",
                "source_url": SOURCE_URL}
    assert model3._validate_filing_facts(
        facts, "0000320193", "8-K", "2025-12-31", source_html=html, **metadata,
    ) == facts
    with pytest.raises(ValueError, match="DocumentPeriodEndDate"):
        model3._validate_filing_facts(
            facts, "0000320193", "8-K", "2025-12-31",
            source_html=html.replace("Item 2.02", "Item 9.01"), **metadata,
        )


@pytest.mark.parametrize(
    ("form", "tagged_date", "cover_date", "accepted"),
    [
        ("8-K", None, "January 2, 2026", True),
        ("8-K/A", None, "January 2, 2026", True),
        ("8-K", None, "January 1, 2026", False),
        ("8-K", "2026-01-01", "January 2, 2026", False),
        ("10-Q", None, "January 2, 2026", False),
    ],
)
def test_untagged_cover_date_fills_only_a_current_report_date(
    form, tagged_date, cover_date, accepted,
):
    def fact(name, value):
        return {
            "context": {"entityIdentifier": "320193"},
            "namespaceUri": "https://xbrl.sec.gov/dei/2026",
            "localName": name,
            "normalizedValue": value,
        }

    facts = [fact("DocumentType", form)]
    if tagged_date:
        facts.append(fact("DocumentPeriodEndDate", tagged_date))
    cover = (
        "<html><body><div hidden>FORM 8-K Date of report "
        "(Date of earliest event reported): February 3, 2026</div>"
        f"<h1>FORM {form}</h1><table><tr>"
        "<td>Date of report (Date of earliest event reported):</td>"
        f"<td>{cover_date}</td></tr></table></body></html>"
    )
    if accepted:
        assert model3._validate_filing_facts(
            facts, "0000320193", form, "2026-01-02", source_html=cover
        ) == facts
    else:
        with pytest.raises(ValueError, match="DocumentPeriodEndDate"):
            model3._validate_filing_facts(
                facts, "0000320193", form, "2026-01-02", source_html=cover
            )


def test_joint_filer_declarations_scope_dimensional_facts():
    namespace = "https://xbrl.sec.gov/dei/2026"
    member = "{https://example.com/taxonomy}JointFiler"

    def fact(name, value, context="primary", dimensions=None):
        return {
            "context": {"entityIdentifier": "320193", "sourceContextIds": [context]},
            "namespaceUri": namespace,
            "localName": name,
            "normalizedValue": value,
            "dimensions": dimensions or [],
        }

    joint = [{"namespaceUri": namespace, "localName": "LegalEntityAxis", "member": member}]
    primary_facts = [
        fact("EntityCentralIndexKey", "320193"),
        fact("DocumentType", "8-K"),
        fact("DocumentPeriodEndDate", "2026-01-01"),
        fact("TradingSymbol", "MAIN", "primary-stock"),
    ]
    joint_facts = [
        fact("EntityCentralIndexKey", "320194", "joint", joint),
        fact("DocumentType", "8-K/A", "joint", joint),
        fact("DocumentPeriodEndDate", "2026-01-01", "joint", joint),
        fact("TradingSymbol", "JOINT", "joint-stock", joint),
    ]
    all_facts = primary_facts + joint_facts

    assert model3._validate_filing_facts(all_facts, "0000320193", "8-K/A", "2026-01-01") == primary_facts
    assert model3._validate_filing_facts(all_facts, "0000320194", "8-K/A", "2026-01-01") == joint_facts


def test_joint_filer_can_validate_shared_cover_without_adding_primary_facts():
    namespace = "https://xbrl.sec.gov/dei/2026"
    member = {"namespaceUri": namespace, "localName": "LegalEntityAxis", "member": "{urn:test}Joint"}

    def fact(concept, value, *, joint=False):
        return {
            "context": {"entityIdentifier": "0000123456", "sourceContextIds": ["joint" if joint else "primary"]},
            "namespaceUri": namespace, "localName": concept, "normalizedValue": value,
            "dimensions": [member] if joint else [],
        }

    primary = [fact("EntityCentralIndexKey", "0000123456"), fact("DocumentType", "8-K"),
               fact("DocumentPeriodEndDate", "2026-01-01"), fact("TradingSymbol", "PRIMARY")]
    joint = [fact("EntityCentralIndexKey", "0000320193", joint=True), fact("TradingSymbol", "JOINT", joint=True)]
    metadata = {"accession_no": "0000320193-26-000001", "source_url": SOURCE_URL}
    assert model3._validate_filing_facts(primary + joint, "0000320193", "8-K", "2026-01-01", **metadata) == joint
    for candidate, source in (
        (primary + joint, SOURCE_URL.replace("/320193/", "/123456/")),
        (primary[1:] + joint, SOURCE_URL),
        (primary + joint + [fact("DocumentType", "10-Q")], SOURCE_URL),
        (primary + joint + [fact("DocumentType", "10-Q", joint=True)], SOURCE_URL),
    ):
        with pytest.raises(ValueError, match="XBRL DocumentType"):
            model3._validate_filing_facts(
                candidate, "0000320193", "8-K", "2026-01-01",
                accession_no=metadata["accession_no"], source_url=source,
            )
    with pytest.raises(ValueError, match="XBRL DocumentPeriodEndDate"):
        model3._validate_filing_facts(primary + joint, "0000320193", "8-K", "2026-01-02", **metadata)


def test_invalid_inline_filing_fails_before_writing():
    store = Store()
    request = request_for(
        "8-K",
        '<html><body><ix:nonNumeric name="dei:DocumentType">8-K</body></html>',
    )
    with pytest.raises(etree.XMLSyntaxError):
        model3.build_xbrl(request, "test-generation", store)
    assert not store.writes
    assert store.records is None


@pytest.mark.parametrize(
    "html,url,error",
    [
        ("<html><body></body></html>", SOURCE_URL, "non-empty archived SEC filing"),
        ("unrecognized response", SOURCE_URL, "non-empty archived SEC filing"),
        ("<html><body>FORM 8-K</body></html>", "https://example.com/8k.htm", "HTTPS SEC archive"),
        (
            '<xbrli:xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance"/>',
            SOURCE_URL,
            "not an XBRL exhibit",
        ),
    ],
)
def test_missing_or_incorrect_source_is_not_published_as_empty(html, url, error):
    with pytest.raises(ValueError, match=error):
        model3._filing_facts(html, url)
