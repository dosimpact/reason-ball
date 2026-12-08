"""Recover an unavailable taxonomy attachment from its SEC submission."""

import re
from functools import cached_property
from pathlib import Path
from urllib.parse import urlparse

import httpx
from lxml import etree  # type: ignore[attr-defined]

_SEC_HOSTS = {"www.sec.gov", "sec.gov"}
_ARCHIVE_PATH = re.compile(
    r"/Archives/edgar/data/(?P<cik>[0-9]{1,10})/(?P<accession>[0-9]{18})/"
    r"(?P<filename>[A-Za-z0-9][A-Za-z0-9_.-]{0,127})"
)
_DOCUMENT = re.compile(
    rb"^<DOCUMENT>[ \t]*\r?$\n(.*?)^</DOCUMENT>[ \t]*\r?$", re.MULTILINE | re.DOTALL
)
_FILENAME = re.compile(rb"^<FILENAME>[ \t]*([^\r\n]+?)[ \t]*\r?$", re.MULTILINE)
_TEXT_START = re.compile(rb"^<TEXT>[ \t]*\r?$\n", re.MULTILINE)
_TEXT_END = re.compile(rb"^</TEXT>[ \t]*\r?$", re.MULTILINE)
_XBRL_START = re.compile(rb"\A<XBRL>[ \t]*\r?\n")
_XBRL_END = re.compile(rb"(?<=\n)</XBRL>[ \t]*(?:\r?\n)?\Z")
_ACCESSION = re.compile(
    rb"^[ \t]*ACCESSION NUMBER:[ \t]*([0-9-]+)[ \t]*\r?$", re.MULTILINE
)
_INLINE_ELEMENT = re.compile(
    rb"<[A-Za-z_][\w.-]*:(?:header|nonNumeric|nonFraction|fraction|footnote)(?=[\s/>])"
)
_HTML_FILENAME = re.compile(rb"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\.html?", re.IGNORECASE)
_MAX_SUBMISSION_BYTES = 64 * 1024 * 1024
_MAX_ATTACHMENT_BYTES = 16 * 1024 * 1024
_MAX_FILING_INDEX_BYTES = 1024 * 1024
_MAX_INLINE_DOCUMENTS = 8
_ROOTS = {
    ".xsd": "{http://www.w3.org/2001/XMLSchema}schema",
    ".xml": "{http://www.xbrl.org/2003/linkbase}linkbase",
}


def _archive_path(url):
    parsed = urlparse(url)
    if (
        parsed.scheme not in {"http", "https"}
        or parsed.netloc.lower() not in _SEC_HOSTS
        or parsed.query
        or parsed.fragment
        or parsed.params
    ):
        return None
    return _ARCHIVE_PATH.fullmatch(parsed.path)


def _submission_bytes(url, user_agent):
    return _download_bytes(url, user_agent, _MAX_SUBMISSION_BYTES)


def _download_bytes(url, user_agent, limit):
    try:
        with httpx.stream(
            "GET",
            url,
            headers={"User-Agent": user_agent},
            follow_redirects=False,
            timeout=30,
        ) as response:
            response.raise_for_status()
            length = response.headers.get("Content-Length", "")
            if (
                length.isascii() and length.isdecimal()
                and (len(length) > 20 or int(length) > limit)
            ):
                return None
            body = bytearray()
            for chunk in response.iter_bytes(chunk_size=64 * 1024):
                if len(body) + len(chunk) > limit:
                    return None
                body.extend(chunk)
            return bytes(body)
    except httpx.HTTPError:
        return None


def _submission_attachment(submission, accession, filename):
    first_document = submission.split(b"<DOCUMENT>", 1)[0]
    if _ACCESSION.findall(first_document) != [accession.encode("ascii")]:
        return None
    requested = filename.encode("ascii")
    found = None
    for document in _DOCUMENT.finditer(submission):
        body = document[1]
        start = _TEXT_START.search(body)
        header = body[: start.start()] if start else body
        names = _FILENAME.findall(header)
        if requested not in names:
            continue
        end = _TEXT_END.search(body, start.end()) if start else None
        if found is not None or names != [requested] or not end:
            return None
        payload = body[start.end() : end.start()]
        wrapped_start = _XBRL_START.match(payload)
        wrapped_end = _XBRL_END.search(payload)
        if wrapped_start and wrapped_end:
            payload = payload[wrapped_start.end() : wrapped_end.start()]
        if len(payload) > _MAX_ATTACHMENT_BYTES or not payload.strip():
            return None
        found = payload
    return found


def _indexed_inline_names(index, archive_path):
    document = etree.HTML(index, parser=etree.HTMLParser(no_network=True))
    if document is None:
        return ()
    tables = document.xpath('//table[@summary="Document Format Files"]')
    if len(tables) != 1:
        return ()
    names = []
    for cell in tables[0].xpath('.//tr/td[3][span[normalize-space(.)="iXBRL"]]'):
        links = cell.findall("a")
        if len(links) != 1:
            return ()
        name = "".join(links[0].itertext()).strip()
        href = links[0].get("href", "").removeprefix("/ix?doc=")
        if not name.isascii() or not _HTML_FILENAME.fullmatch(name.encode("ascii")):
            return ()
        if href != archive_path + name or name in names:
            return ()
        names.append(name)
        if len(names) > _MAX_INLINE_DOCUMENTS:
            return ()
    return tuple(names)


class SubmissionTaxonomyFallback:
    def __init__(self, source_url, user_agent, directory):
        self.source = _archive_path(source_url)
        self.user_agent = user_agent
        self.directory = Path(directory)
        self.files = {}

    @cached_property
    def submission(self):
        digits = self.source["accession"]
        accession = f"{digits[:10]}-{digits[10:12]}-{digits[12:]}"
        return accession, _submission_bytes(
            self.archive_url + f"{accession}.txt", self.user_agent
        )

    @property
    def archive_url(self):
        return f"https://www.sec.gov/Archives/edgar/data/{self.source['cik']}/{self.source['accession']}/"

    def _indexed_inline_document_sources(self, accession):
        base = self.archive_url
        index = _download_bytes(
            base + f"{accession}-index.htm", self.user_agent, _MAX_FILING_INDEX_BYTES
        )
        if index is None:
            return None, ()
        names = _indexed_inline_names(index, urlparse(base).path)
        primary_name = self.source["filename"]
        if primary_name not in names or len(names) < 2:
            return None, ()
        documents = {
            name: _download_bytes(base + name, self.user_agent, _MAX_ATTACHMENT_BYTES)
            for name in names
        }
        if not all(documents.values()):
            return None, ()
        primary = documents.pop(primary_name)
        return primary, tuple(documents.values())

    def inline_document_sources(self):
        if self.source is None:
            return None, ()
        accession, submission = self.submission
        if submission is None:
            return self._indexed_inline_document_sources(accession)
        primary_name = self.source["filename"]
        primary = _submission_attachment(submission, accession, primary_name)
        if primary is None:
            return None, ()
        names = set()
        for document in _DOCUMENT.finditer(submission):
            body = document[1]
            start = _TEXT_START.search(body)
            if not start or not _INLINE_ELEMENT.search(body, start.end()):
                continue
            filenames = _FILENAME.findall(body[:start.start()])
            if len(filenames) == 1 and _HTML_FILENAME.fullmatch(filenames[0]):
                names.add(filenames[0].decode("ascii"))
        siblings = (
            attachment for name in sorted(names - {primary_name})
            if (attachment := _submission_attachment(submission, accession, name)) is not None
        )
        return primary, siblings

    def file(self, url):
        match = _archive_path(url)
        if (
            match is None
            or self.source is None
            or match["cik"] != self.source["cik"]
            or match["accession"] != self.source["accession"]
        ):
            return None
        filename = match["filename"]
        expected_root = _ROOTS.get(Path(filename).suffix.lower())
        if expected_root is None:
            return None
        if filename in self.files:
            return self.files[filename]
        output = self.directory / filename
        if output.exists():
            return None
        accession, submission = self.submission
        attachment = (
            _submission_attachment(submission, accession, filename)
            if submission is not None
            else None
        )
        if attachment is None:
            return None
        try:
            root = etree.fromstring(
                attachment,
                parser=etree.XMLParser(resolve_entities=False, no_network=True),
            )
        except etree.XMLSyntaxError:
            return None
        if root.tag != expected_root or root.getroottree().docinfo.doctype:
            return None
        output.write_bytes(attachment)
        self.files[filename] = str(output)
        return self.files[filename]
