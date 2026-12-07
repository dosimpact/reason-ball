from pathlib import Path

import httpx
import pytest

from domains.sec_modeling import sec_taxonomy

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
