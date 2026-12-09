"""OCR image-only primary filings using their same-accession SEC page images."""

import binascii
import io
import os
import re
import shutil
import subprocess
from hashlib import sha256
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from PIL import Image

from domains.sec_modeling.sec_taxonomy import (
    _download_bytes,
    _submission_attachment,
    _submission_bytes,
)
from domains.tenk.document_structure import (
    NoVisibleFilingText,
    ScannedPage,
    is_sec_filing_document_url,
    structure_scanned_filing,
)

_IMAGE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,126}\.(?:jpe?g|png)", re.IGNORECASE)
_MAX_PAGES = 200
_MAX_IMAGE_BYTES = 4 * 1024 * 1024
_MAX_IMAGE_PIXELS = 25_000_000


def _page_image_names(raw):
    body = BeautifulSoup(raw.decode("utf-8"), "html.parser").body
    images = body.find_all("img") if body is not None else []
    if not 0 < len(images) <= _MAX_PAGES:
        return []
    names = []
    for page, image in enumerate(images, 1):
        name = image.get("src", "")
        if (
            not _IMAGE_NAME.fullmatch(name)
            or image.get("alt", "").strip().casefold() != f"page {page}"
        ):
            return []
        names.append(name)
    return names if len(names) == len(set(names)) else []


def _transcribe(binary, image, page):
    try:
        with Image.open(io.BytesIO(image)) as decoded:
            if (
                decoded.format not in {"JPEG", "PNG"}
                or decoded.width * decoded.height > _MAX_IMAGE_PIXELS
            ):
                raise ValueError(f"SEC scan page {page} exceeds image constraints")
        output = subprocess.run(
            [binary, "stdin", "stdout", "-l", "eng", "--psm", "3"],
            input=image, capture_output=True, timeout=30, check=True,
            env={**os.environ, "OMP_THREAD_LIMIT": "1"},
        )
    except (OSError, Image.DecompressionBombError, subprocess.SubprocessError) as error:
        raise ValueError(f"Unable to OCR SEC scan page {page}") from error
    return output.stdout.decode("utf-8").strip()


def _submission_image(submission, accession_no, name):
    attachment = _submission_attachment(submission, accession_no, name) if submission else None
    if not attachment:
        return None
    lines = [line for line in attachment.splitlines() if line]
    header = rb"begin [0-7]{3} " + re.escape(name.encode("ascii"))
    if len(lines) < 3 or not re.fullmatch(header, lines[0]) or lines[-1] != b"end":
        return None
    image = bytearray()
    try:
        for line in lines[1:-1]:
            image.extend(binascii.a2b_uu(line))
            if len(image) > _MAX_IMAGE_BYTES:
                return None
    except binascii.Error:
        return None
    return bytes(image) or None


def read_scanned_filing(raw, metadata, progress, cancelled):
    if not is_sec_filing_document_url(metadata.cik, metadata.accession_no, metadata.source_url):
        raise NoVisibleFilingText("SEC primary document has no supported visible text")
    names = _page_image_names(raw)
    if not names:
        raise NoVisibleFilingText("SEC primary document has no supported visible text")
    binary = shutil.which("tesseract")
    if not binary:
        raise ValueError("Tesseract is required to search this scanned SEC filing")
    user_agent = os.getenv("SEC_USER_AGENT", "ReasonHwang research contact@example.com")
    if cancelled():
        raise InterruptedError("Execution cancelled")
    submission_url = urljoin(metadata.source_url, metadata.accession_no + ".txt")
    submission = _submission_bytes(submission_url, user_agent)
    pages = []
    for number, name in enumerate(names, 1):
        if cancelled():
            raise InterruptedError("Execution cancelled")
        url = urljoin(metadata.source_url, name)
        image = _submission_image(submission, metadata.accession_no, name)
        if not image:
            image = _download_bytes(url, user_agent, _MAX_IMAGE_BYTES)
        if not image:
            raise ValueError(f"SEC scan page {number} could not be fetched")
        if cancelled():
            raise InterruptedError("Execution cancelled")
        text = _transcribe(binary, image, number)
        if text:
            pages.append(ScannedPage(number, text, url, sha256(image).hexdigest()))
        progress(workUnitId=f"ocr:{number}", completed=number, total=len(names), status="SUCCEEDED")
    return structure_scanned_filing(raw, metadata, pages)
