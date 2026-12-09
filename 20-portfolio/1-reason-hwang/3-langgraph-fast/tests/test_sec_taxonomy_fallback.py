from pathlib import Path

import httpx
import pytest
from lxml import etree

from domains.sec_modeling import sec_taxonomy
from domains.sec_modeling.inline_document_set import (
    FACT_FOOTNOTE,
    INLINE,
    INSTANCE,
    RELATIONSHIP,
    resolve_document_set,
)
from domains.sec_modeling.model3 import source_xpath

ARCHIVE = "https://www.sec.gov/Archives/edgar/data/6281/000000628126000087/"
ACCESSION = "0000006281-26-000087"
LABEL = b'<linkbase xmlns="http://www.xbrl.org/2003/linkbase"/>'
SCHEMA = b'<schema xmlns="http://www.w3.org/2001/XMLSchema"/>'


def submission(documents, accession=ACCESSION):
    header = f"<SEC-HEADER>\nACCESSION NUMBER:\t{accession}\n</SEC-HEADER>\n"
    return header.encode() + b"".join(
        b"<DOCUMENT>\n<FILENAME>"
        + filename.encode()
        + b"\n<TEXT>\n"
        + body
        + b"\n</TEXT>\n</DOCUMENT>\n"
        for filename, body in documents
    )


def test_fallback_reads_exact_attachments_from_one_sec_submission(
    monkeypatch, tmp_path
):
    calls = []

    def download(url, user_agent):
        calls.append((url, user_agent))
        return submission(
            [
                ("file.htm", b"<html><body>Source report</body></html>"),
                ("label.xml", b"<XBRL>\n" + LABEL + b"\n</XBRL>"),
                ("schema.xsd", SCHEMA),
            ]
        ).replace(b"\n", b"\r\n")

    monkeypatch.setattr(sec_taxonomy, "_submission_bytes", download)
    fallback = sec_taxonomy.SubmissionTaxonomyFallback(
        ARCHIVE + "file.htm", "Research operations contact@example.com", tmp_path
    )
    assert Path(fallback.file(ARCHIVE + "label.xml")).read_bytes() == LABEL + b"\r\n"
    assert Path(fallback.file(ARCHIVE + "schema.xsd")).read_bytes() == SCHEMA + b"\r\n"
    assert Path(fallback.file(ARCHIVE + "label.xml")).read_bytes() == LABEL + b"\r\n"
    assert fallback.file(ARCHIVE + "missing.xml") is None
    assert calls == [
        (ARCHIVE + ACCESSION + ".txt", "Research operations contact@example.com")
    ]


@pytest.mark.parametrize(
    "url",
    [
        ARCHIVE.replace("www.sec.gov", "sec.gov.example.org") + "label.xml",
        ARCHIVE.replace("www.sec.gov", "www.sec.gov:8443") + "label.xml",
        ARCHIVE.replace("www.sec.gov", "fake@www.sec.gov") + "label.xml",
        ARCHIVE.replace("000000628126000087", "000000628126000088") + "label.xml",
        ARCHIVE.replace("/6281/", "/1111/") + "label.xml",
        ARCHIVE + "../label.xml",
        ARCHIVE + "%2e%2e/label.xml",
        ARCHIVE + "label.xml?redirect=1",
        ARCHIVE + "label.xml#fragment",
        ARCHIVE + "file.htm",
        "file:///label.xml",
    ],
)
def test_fallback_does_not_fetch_outside_the_taxonomy_accession(
    url, monkeypatch, tmp_path
):
    monkeypatch.setattr(
        sec_taxonomy, "_submission_bytes", lambda *_: pytest.fail("unexpected fetch")
    )
    fallback = sec_taxonomy.SubmissionTaxonomyFallback(
        ARCHIVE + "file.htm", "user-agent", tmp_path
    )
    assert fallback.file(url) is None


@pytest.mark.parametrize(
    "body",
    [
        submission([("label.xml", LABEL)], accession="0000006281-26-000088"),
        submission([("label.xml", LABEL), ("label.xml", LABEL)]),
        submission([("other.xml", LABEL)]),
        submission([("label.xml", SCHEMA)]),
        submission([("label.xml", b"<linkbase")]),
        submission([("label.xml", b"<!DOCTYPE linkbase>" + LABEL)]),
        None,
    ],
)
def test_fallback_rejects_missing_ambiguous_or_invalid_attachments(
    body, monkeypatch, tmp_path
):
    monkeypatch.setattr(sec_taxonomy, "_submission_bytes", lambda *_: body)
    fallback = sec_taxonomy.SubmissionTaxonomyFallback(
        ARCHIVE + "file.htm", "user-agent", tmp_path
    )
    assert fallback.file(ARCHIVE + "label.xml") is None
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("case", ["resolved", "wrong-accession", "changed-fact", "duplicate-context", "ambiguous-donor"])
def test_inline_document_set_preserves_primary_paths_and_uses_only_referenced_resources(
    case, monkeypatch, tmp_path
):
    def document(content):
        return (
            '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:ix="http://www.xbrl.org/2013/inlineXBRL" '
            'xmlns:xbrli="http://www.xbrl.org/2003/instance" xmlns:dei="https://xbrl.sec.gov/dei/2026">'
            f'<body>{content}</body></html>'
        ).encode()

    primary = document('<p><ix:nonNumeric id="f-1" name="dei:DocumentType" contextRef="issuer">8-K</ix:nonNumeric></p>')
    contexts = '<xbrli:context id="issuer"/><xbrli:context id="irrelevant"/>'
    if case == "duplicate-context":
        contexts += '<xbrli:context id="issuer"/>'
    donor = document(
        '<div style="display:none"><ix:header>'
        '<ix:hidden><ix:nonNumeric name="dei:EntityRegistrantName" contextRef="irrelevant">Exhibit</ix:nonNumeric></ix:hidden>'
        '<ix:references/><ix:resources>' + contexts + '</ix:resources></ix:header></div>'
    )
    archived = primary.replace(b"8-K", b"10-K") if case == "changed-fact" else primary
    documents = [("report.htm", archived), ("exhibit.htm", donor)]
    if case == "ambiguous-donor":
        documents.append(("other.htm", donor))
    accession = "0000006281-26-000088" if case == "wrong-accession" else ACCESSION
    monkeypatch.setattr(sec_taxonomy, "_submission_bytes", lambda *_: submission(documents, accession))
    fallback = sec_taxonomy.SubmissionTaxonomyFallback(ARCHIVE + "report.htm", "user-agent", tmp_path)
    root = etree.fromstring(primary)
    original_path = source_xpath(root.find(".//" + INLINE + "nonNumeric"))

    resolve_document_set(root, fallback)

    facts = root.findall(".//" + INLINE + "nonNumeric")
    assert [(f.get("id"), source_xpath(f)) for f in facts] == [("f-1", original_path)]
    resources = root.findall(".//" + INSTANCE + "context")
    assert [r.get("id") for r in resources] == (["issuer"] if case == "resolved" else [])
    assert bool(root.findall(".//" + INLINE + "references")) is (case == "resolved")


@pytest.mark.parametrize(
    "case",
    ["resolved", "mixed-endpoints", "missing-target", "duplicate-target",
     "split-exhibit", "changed-relationship"],
)
def test_exhibit_only_footnote_links_require_verified_endpoints(
    case, monkeypatch, tmp_path,
):
    def document(content):
        return (
            '<html xmlns="http://www.w3.org/1999/xhtml" '
            'xmlns:ix="http://www.xbrl.org/2013/inlineXBRL">'
            f'<body>{content}</body></html>'
        ).encode()

    sources = "local-fact exhibit-fact" if case == "mixed-endpoints" else "exhibit-fact"
    primary = document(
        '<ix:header><ix:resources>'
        f'<ix:relationship arcrole="{FACT_FOOTNOTE}" fromRefs="local-fact" toRefs="local-note"/>'
        f'<ix:relationship arcrole="{FACT_FOOTNOTE}" fromRefs="{sources}" toRefs="exhibit-note"/>'
        '</ix:resources></ix:header>'
        '<ix:nonNumeric id="local-fact">Primary fact</ix:nonNumeric>'
        '<ix:footnote id="local-note">Local detail</ix:footnote>'
    )
    exhibit_fact = '<ix:nonNumeric id="exhibit-fact">Exhibit fact</ix:nonNumeric>'
    exhibit_note = '<ix:footnote id="exhibit-note">Exhibit detail</ix:footnote>'
    archive_primary = (
        primary.replace(b'toRefs="exhibit-note"', b'toRefs="changed-note"')
        if case == "changed-relationship" else primary
    )
    archive_exhibit = document(
        exhibit_fact + ("" if case in {"missing-target", "split-exhibit"} else exhibit_note)
    )
    documents = [("report.htm", archive_primary), ("exhibit.htm", archive_exhibit)]
    if case in {"duplicate-target", "split-exhibit"}:
        documents.append(("other.htm", document(exhibit_note)))
    monkeypatch.setattr(sec_taxonomy, "_submission_bytes", lambda *_: submission(documents))
    archive = sec_taxonomy.SubmissionTaxonomyFallback(ARCHIVE + "report.htm", "test", tmp_path)
    root = etree.fromstring(primary)
    fact = root.find(".//" + INLINE + "nonNumeric")
    original_path = source_xpath(fact)

    resolve_document_set(root, archive)

    assert root.xpath(original_path) == [fact]
    assert [element.get("id") for element in root.iter(INLINE + "nonNumeric")] == ["local-fact"]
    assert [link.get("toRefs") for link in root.iter(RELATIONSHIP)] == (
        ["local-note"] if case == "resolved" else ["local-note", "exhibit-note"]
    )


@pytest.mark.parametrize("status, content", [(200, b"12345"), (302, b"x"), (404, b"x")])
def test_fallback_bounds_download_size_and_rejects_redirects(
    monkeypatch, status, content
):
    seen = []

    def send(request):
        seen.append(request)
        return httpx.Response(status, content=content)

    with httpx.Client(transport=httpx.MockTransport(send)) as client:
        monkeypatch.setattr(sec_taxonomy.httpx, "stream", client.stream)
        monkeypatch.setattr(sec_taxonomy, "_MAX_SUBMISSION_BYTES", 4)
        assert (
            sec_taxonomy._submission_bytes(ARCHIVE + ACCESSION + ".txt", "user-agent")
            is None
        )
    assert len(seen) == 1 and seen[0].headers["User-Agent"] == "user-agent"


@pytest.mark.parametrize("case", ["valid", "other-accession", "duplicate", "missing-donor"])
def test_large_inline_document_set_uses_only_exact_indexed_documents(case, monkeypatch, tmp_path):
    base_path = "/Archives/edgar/data/6281/000000628126000087/"

    def row(name, href):
        return f'<tr><td>1</td><td>Document</td><td><a href="{href}">{name}</a><span>iXBRL</span></td></tr>'

    index = '<table summary="Document Format Files">'
    index += row("report.htm", "/ix?doc=" + base_path + "report.htm")
    donor_path = base_path if case != "other-accession" else base_path.replace("087/", "088/")
    donor = row("exhibit.htm", "/ix?doc=" + donor_path + "exhibit.htm")
    index += donor
    if case == "duplicate":
        index += donor
    index += "</table>"
    requests = []

    def send(request):
        url = str(request.url)
        requests.append(url)
        if url == ARCHIVE + ACCESSION + ".txt":
            return httpx.Response(200, headers={"Content-Length": str(81 * 1024 * 1024)}, content=b"x")
        if url == ARCHIVE + ACCESSION + "-index.htm":
            return httpx.Response(200, text=index)
        if url == ARCHIVE + "report.htm":
            return httpx.Response(200, content=b"primary")
        if url == ARCHIVE + "exhibit.htm":
            return httpx.Response(404) if case == "missing-donor" else httpx.Response(200, content=b"donor")
        pytest.fail(f"Unexpected SEC request: {url}")

    with httpx.Client(transport=httpx.MockTransport(send)) as client:
        monkeypatch.setattr(sec_taxonomy.httpx, "stream", client.stream)
        archive = sec_taxonomy.SubmissionTaxonomyFallback(ARCHIVE + "report.htm", "user-agent", tmp_path)
        expected = (b"primary", (b"donor",)) if case == "valid" else (None, ())
        assert archive.inline_document_sources() == expected

    assert requests[:2] == [ARCHIVE + ACCESSION + ".txt", ARCHIVE + ACCESSION + "-index.htm"]
    assert requests[2:] == (
        [ARCHIVE + "report.htm", ARCHIVE + "exhibit.htm"] if case in {"valid", "missing-donor"} else []
    )
