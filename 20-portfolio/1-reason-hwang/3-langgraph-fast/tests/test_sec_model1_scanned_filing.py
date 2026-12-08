import binascii
import hashlib
from dataclasses import replace

import pytest

from domains.sec_modeling import scanned_filing
from domains.sec_modeling.chunking import item_search_chunks
from domains.tenk.document_structure import FilingMetadata, NoVisibleFilingText, parse_filing_document


METADATA = FilingMetadata(
    "0000006281", "Example Inc.", "EXM", "0000006281-26-000087", "2026-01-02", "2025-12-31",
    "https://www.sec.gov/Archives/edgar/data/6281/000000628126000087/report.htm",
)
SCAN = b'<html><body><img src="scan.jpg" alt="Page 1"></body></html>'


def submission(image, filename="scan.jpg"):
    encoded = b"".join(binascii.b2a_uu(image[offset:offset + 45]) for offset in range(0, len(image), 45))
    name = filename.encode()
    return (
        b"<SEC-HEADER>\nACCESSION NUMBER: " + METADATA.accession_no.encode() + b"\n</SEC-HEADER>\n"
        b"<DOCUMENT>\n<TYPE>GRAPHIC\n<FILENAME>" + name + b"\n<TEXT>\nbegin 644 "
        + name + b"\n" + encoded + b"`\nend\n</TEXT>\n</DOCUMENT>\n"
    )


def test_scanned_annual_filing_preserves_wrapper_and_page_hashes(monkeypatch):
    image = b"sample archive image bytes"
    archive = submission(image)
    calls = []
    monkeypatch.setattr(scanned_filing.shutil, "which", lambda _: "/opt/tesseract")
    monkeypatch.setattr(scanned_filing, "_submission_bytes", lambda url, _: calls.append(url) or archive)
    monkeypatch.setattr(scanned_filing, "_download_bytes", lambda *_: pytest.fail("Use archived GRAPHIC bytes"))

    def transcribe(binary, source, page):
        assert (binary, source, page) == ("/opt/tesseract", image, 1)
        return "Total revenue was $250,000 <script>for the fiscal year</script>."

    monkeypatch.setattr(scanned_filing, "_transcribe", transcribe)
    with pytest.raises(NoVisibleFilingText):
        parse_filing_document(SCAN, METADATA)
    graph = scanned_filing.read_scanned_filing(SCAN, METADATA, lambda **_: None, lambda: False)

    item, = [node["properties"] for node in graph["nodes"] if node["labels"] == ["Item"]]
    assert graph["summary"]["sourceHash"] == hashlib.sha256(SCAN).hexdigest()
    assert item["itemCode"] == "PAGE-001"
    assert item["sourceImageSha256"] == hashlib.sha256(image).hexdigest()
    assert item["sourceImageUrl"] == METADATA.source_url.replace("report.htm", "scan.jpg")
    assert item["textOrigin"] == "ocr"
    assert "<script>" not in item["displayHtml"] and "&lt;script&gt;" in item["displayHtml"]
    assert any("$250,000" in text for text in item_search_chunks(item, METADATA.name))
    assert calls == [METADATA.source_url.replace("report.htm", METADATA.accession_no + ".txt")]


@pytest.mark.parametrize("raw, source_url", [
    (SCAN.replace(b"scan.jpg", b"https://example.com/scan.jpg"), METADATA.source_url),
    (SCAN.replace(b"scan.jpg", b"../other/scan.jpg"), METADATA.source_url),
    (SCAN.replace(b"Page 1", b"Logo"), METADATA.source_url),
    (SCAN, METADATA.source_url.replace("000000628126000087", "000000628126000088")),
])
def test_ocr_does_not_fetch_unverified_page_sources(raw, source_url, monkeypatch):
    monkeypatch.setattr(scanned_filing, "_submission_bytes", lambda *_: pytest.fail("Unexpected SEC fetch"))
    monkeypatch.setattr(scanned_filing, "_download_bytes", lambda *_: pytest.fail("Unexpected image fetch"))
    with pytest.raises(NoVisibleFilingText):
        scanned_filing.read_scanned_filing(raw, replace(METADATA, source_url=source_url), lambda **_: None, lambda: False)


def test_ocr_requires_a_complete_download(monkeypatch):
    monkeypatch.setattr(scanned_filing.shutil, "which", lambda _: "/opt/tesseract")
    monkeypatch.setattr(scanned_filing, "_submission_bytes", lambda *_: None)
    monkeypatch.setattr(scanned_filing, "_download_bytes", lambda *_: None)
    with pytest.raises(ValueError, match="scan page 1 could not be fetched"):
        scanned_filing.read_scanned_filing(SCAN, METADATA, lambda **_: None, lambda: False)
