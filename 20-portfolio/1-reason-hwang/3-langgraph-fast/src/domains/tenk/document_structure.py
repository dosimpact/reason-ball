"""Deterministic model-1 extraction for stored SEC primary documents.

No LLM, embeddings, XBRL facts, raw-HTML storage, or external read dependency.
The strict annual sample parser and general filing parser share the graph format.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import datetime, time
from html import escape
from typing import Any
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup
from bs4.element import Comment, NavigableString, Tag

PARSER_VERSION = "sec-model1/2.10"
SUPPORTED_FILING_FORMS = ("10-K", "10-K/A", "10-Q", "10-Q/A", "8-K", "8-K/A")
# Exact Model 1 originals with different submitted and tagged report dates.
_PINNED_SOURCE_PERIOD_DATES = {
    # ACCESS: The SEC header reports May 9, while the original cover tags May 13.
    # https://www.sec.gov/Archives/edgar/data/843006/000084300625000018/0000843006-25-000018.txt
    (
        "0000843006",
        "0000843006-25-000018",
        "https://www.sec.gov/Archives/edgar/data/843006/000084300625000018/accs_8k.htm",
        "8-K",
        "2025-05-09",
        "2025-05-13",
    ): ("bbb048afd6b20968c5294175fb1f3493612b52e4700bcf9844dcee3836351080", "2025-05-13"),
    # Westwood: The SEC index and cover report March 5, while the hidden tag records March 6.
    # https://www.sec.gov/Archives/edgar/data/1165002/000116500225000026/0001165002-25-000026-index.htm
    (
        "0001165002",
        "0001165002-25-000026",
        "https://www.sec.gov/Archives/edgar/data/1165002/000116500225000026/whg-20250306.htm",
        "8-K",
        "2025-03-05",
        "2025-03-06",
    ): ("ca9cfc12f0a3107581a42c99dcc29807a2075e24f609f4da34729ef287b1b358", "2025-03-06"),
    # Union Electric: The SEC index, common cover and issuer context report February 26.
    # Only Union Electric's DEI report-date fact records February 27.
    # https://www.sec.gov/Archives/edgar/data/100826/000110465925019378/0001104659-25-019378-index.htm
    (
        "0000100826",
        "0001104659-25-019378",
        "https://www.sec.gov/Archives/edgar/data/100826/000110465925019378/tm257977d1_8k.htm",
        "8-K",
        "2025-02-26",
        "2025-03-03",
    ): ("efa098a39075ee84c2b274dbf4574b94495fa354d069c332ec704557647ab0fe", "2025-02-27"),
    # BGSF: The SEC index reports November 5. The cover and signature tags both report November 6.
    # https://www.sec.gov/Archives/edgar/data/1474903/000147490324000087/0001474903-24-000087-index.htm
    (
        "0001474903",
        "0001474903-24-000087",
        "https://www.sec.gov/Archives/edgar/data/1474903/000147490324000087/bgsf-20241106.htm",
        "8-K",
        "2024-11-05",
        "2024-11-07",
    ): ("261677c38eb9b24b693f6b855102c9a5098a235988d5aaae48ff67695c0fe869", "2024-11-06"),
}
# EDGAR lists ERP as CIK 931182 for these originals. Their XBRL member declares 1364169.
_PINNED_ERP_ORIGINALS = {
    # https://www.sec.gov/Archives/edgar/data/906107/000095017025062853/0000950170-25-062853-index.htm
    (
        "0000931182",
        "0000950170-25-062853",
        "https://www.sec.gov/Archives/edgar/data/931182/000095017025062853/eqr-20250501.htm",
        "8-K",
        "2025-05-01",
        "2025-05-02",
    ): (
        "ee89b4fe6dbe8cb78071718f0ca5ad97f1dd46e0cad661893b5392a6e4fb42d7",
        "C_0164cd08-2a46-4780-82aa-e90a4ef3fec8",
        "C_9fba9e1a-8eb6-4721-bc06-ded07aa2d4ab",
    ),
    # https://www.sec.gov/Archives/edgar/data/906107/000119312524281281/0001193125-24-281281-index.htm
    (
        "0000931182",
        "0001193125-24-281281",
        "https://www.sec.gov/Archives/edgar/data/931182/000119312524281281/d865931d8k.htm",
        "8-K",
        "2024-12-12",
        "2024-12-18",
    ): (
        "e12ec10729c5ee9cccc77f3d4b38d344382d5340029bd05e501084cc4e507ba8",
        "P12_12_2024To12_12_2024",
        "P12_12_2024To12_12_2024_ErpOperatingLimitedPartnershipMemberdeiLegalEntityAxis",
    ),
    # https://www.sec.gov/Archives/edgar/data/906107/000095017024105173/0000950170-24-105173-index.htm
    (
        "0000931182",
        "0000950170-24-105173",
        "https://www.sec.gov/Archives/edgar/data/931182/000095017024105173/eqr-20240909.htm",
        "8-K",
        "2024-09-09",
        "2024-09-10",
    ): (
        "824945ad613cb234b8cb7b687ec8034420209d0528212d7a9e390a913c9a7ef5",
        "C_b617ed82-35e9-4bd7-ae2a-7c5afa0a6e62",
        "C_78097e59-c901-4b76-9e20-8318f937615f",
    ),
    # https://www.sec.gov/Archives/edgar/data/906107/000095017024033530/0000950170-24-033530-index.htm
    (
        "0000931182",
        "0000950170-24-033530",
        "https://www.sec.gov/Archives/edgar/data/931182/000095017024033530/eqr-20240319.htm",
        "8-K",
        "2024-03-19",
        "2024-03-19",
    ): (
        "3621226033813f266cb8b588f2d9aa853245df1fc573d33a2b4a181e4ca744b4",
        "C_1dd1547b-3ec7-4b76-8a7e-4ceb6d040866",
        "C_3d881516-232d-43b7-8a55-8325235e9d4e",
    ),
}
# The joint cover and SEC filing index identify Spire Inc., but the common
# XBRL context declares the co-filer Spire Missouri Inc.'s CIK.
# https://www.sec.gov/Archives/edgar/data/119312524199521/0001193125-24-199521-index.html
_SPIRE_ORIGINAL_METADATA = (
    "0001126956",
    "0001193125-24-199521",
    "https://www.sec.gov/Archives/edgar/data/1126956/000119312524199521/d845150d8k.htm",
    "8-K",
    "2024-08-13",
    "2024-08-13",
)
_SPIRE_ORIGINAL_SHA256 = "18403be49e27f875c1b8d18a2ac4474c4def02002d9304f064356875b6a3240a"
_SPIRE_ORIGINAL_CONTEXT = "P08_13_2024To08_13_2024"
_ENGLISH_REPORT_DATE = r"[A-Za-z]+\.?\s*,?\s*[0-9]{1,2}(?:st|nd|rd|th)?\s*,\s*[0-9]{4}"
_CURRENT_REPORT_COVER_START = r"\bFORM\s+8-K(?:/A)?\b.{0,2500}?"
_CURRENT_REPORT_DATE_LABEL = r"\bDate of report\s*\(\s*Date of earliest event reported\s*\)"
_CURRENT_REPORT_DATE_AFTER_LABEL = re.compile(
    rf"{_CURRENT_REPORT_COVER_START}{_CURRENT_REPORT_DATE_LABEL}\s*:?\s*({_ENGLISH_REPORT_DATE})\b",
    re.IGNORECASE,
)
_CURRENT_REPORT_DATE_BEFORE_LABEL = re.compile(
    rf"{_CURRENT_REPORT_COVER_START}\b({_ENGLISH_REPORT_DATE})\b\s+{_CURRENT_REPORT_DATE_LABEL}",
    re.IGNORECASE,
)
_CURRENT_REPORT_ITEM = re.compile(r"\bItem\s+(\d{1,2})\s*\.\s*(\d{2})\b", re.IGNORECASE)
_EARNINGS_PERIOD_END = re.compile(
    r"\b(?:fiscal\s+)?(?:quarter(?:\s+and\s+(?:full\s+|fiscal\s+)?year)?"
    r"|period|(?:full\s+)?year)\s+end(?:ed|ing)\s+"
    rf"({_ENGLISH_REPORT_DATE})\b",
    re.IGNORECASE,
)
ITEM_CODES = (
    "1",
    "1A",
    "1B",
    "1C",
    "2",
    "3",
    "4",
    "5",
    "6",
    "7",
    "7A",
    "8",
    "9",
    "9A",
    "9B",
    "9C",
    "10",
    "11",
    "12",
    "13",
    "14",
    "15",
    "16",
)
ITEM_HEADER = re.compile(r"^Item\s+(\d{1,2}(?:\.?[A-C])?)\s*\.\s*(.+)$", re.IGNORECASE)
FILING_ITEM_HEADER = re.compile(
    r"^Item\s+(\d{1,2}(?:\.\d{2}|[A-C])?)(?:\s*[.:–—-]\s*|\s+)(.*)$",
    re.IGNORECASE,
)
PERIODIC_ITEM_HEADER = re.compile(
    r"^Item\s+(\d{1,2}(?:\.?[A-C])?)(?:\s*[.:–—-]\s*|\s+)(.*)$",
    re.IGNORECASE,
)
PART_HEADER = re.compile(r"^Part\s+(II|I)\b(?:\s*[.:–—-]?\s*.*)?$", re.IGNORECASE)
ANNUAL_COVERAGE = (
    "Cover, TOC and pre-Item preamble excluded; consecutive Item ranges retained up "
    "to trailing SIGNATURES. Excluded ranges counted, not represented as Items."
)
ALLOWED_TAGS = {
    "div",
    "p",
    "span",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "table",
    "thead",
    "tbody",
    "tfoot",
    "tr",
    "th",
    "td",
    "caption",
    "colgroup",
    "col",
    "ul",
    "ol",
    "li",
    "dl",
    "dt",
    "dd",
    "strong",
    "b",
    "em",
    "i",
    "u",
    "s",
    "sub",
    "sup",
    "br",
    "hr",
    "a",
    "blockquote",
    "pre",
}
DROP_TAGS = {
    "script",
    "style",
    "iframe",
    "object",
    "embed",
    "form",
    "input",
    "button",
    "select",
    "textarea",
    "link",
    "meta",
    "base",
    "svg",
    "math",
    "img",
    "canvas",
    "video",
    "audio",
    "source",
}
BLOCK_TAGS = {
    "div",
    "p",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "table",
    "tr",
    "ul",
    "ol",
    "li",
    "dl",
    "dt",
    "dd",
    "blockquote",
    "pre",
    "br",
    "hr",
}
STYLE_PROPERTIES = {
    "text-align",
    "vertical-align",
    "font-weight",
    "font-style",
    "text-decoration",
    "color",
    "background-color",
    "border",
    "border-top",
    "border-bottom",
    "border-left",
    "border-right",
    "border-collapse",
    "padding",
    "padding-top",
    "padding-bottom",
    "padding-left",
    "padding-right",
    "margin-top",
    "margin-bottom",
    "margin-left",
    "margin-right",
    "width",
    "min-width",
    "max-width",
    "text-indent",
    "white-space",
}


@dataclass(frozen=True)
class FilingMetadata:
    cik: str
    name: str
    ticker: str
    accession_no: str
    filing_date: str | None
    report_date: str | None
    source_url: str
    form_type: str = "10-K"
    accepted_at: str | None = None
    file_number: str | None = None

    def validate(self) -> None:
        if not re.fullmatch(r"\d{10}", self.cik):
            raise ValueError("CIK must be ten digits")
        if not re.fullmatch(r"\d{10}-\d{2}-\d{6}", self.accession_no):
            raise ValueError("Invalid accession number")
        if self.form_type not in SUPPORTED_FILING_FORMS:
            raise ValueError(f"Unsupported SEC filing form: {self.form_type}")
        if not self.name or not self.ticker:
            raise ValueError("Company name and ticker are required")


class NoVisibleFilingText(ValueError):
    pass


@dataclass(frozen=True)
class ScannedPage:
    number: int
    text: str
    image_url: str
    image_sha256: str


def sha256(value: bytes | str) -> str:
    return hashlib.sha256(
        value.encode("utf-8") if isinstance(value, str) else value
    ).hexdigest()


def _clean_style(style: str) -> str:
    safe = []
    for declaration in style.split(";"):
        key, separator, value = declaration.partition(":")
        key, value = key.strip().lower(), value.strip()
        if (
            separator
            and key in STYLE_PROPERTIES
            and re.fullmatch(r"[\w\s#.,%()'\-]+", value)
        ) and not re.search(r"url|expression|var\(|attr\(|\\", value, re.IGNORECASE):
            safe.append(f"{key}:{value}")
    return ";".join(safe)


def sanitize_html(html: str) -> str:
    """Allow only inert display markup; unwrap inline facts, remove hidden metadata."""
    soup = BeautifulSoup(html, "html.parser")
    for comment in soup.find_all(string=lambda text: isinstance(text, Comment)):
        comment.extract()
    for tag in list(soup.find_all(True)):
        if tag.name is None or tag.attrs is None:
            continue
        name = tag.name.lower()
        style = str(tag.get("style", ""))
        hidden = tag.has_attr("hidden") or bool(
            re.search(
                r"(?:display\s*:\s*none|visibility\s*:\s*hidden)", style, re.IGNORECASE
            )
        )
        if (
            hidden
            or name in DROP_TAGS
            or name in {"ix:header", "ix:hidden", "ix:references", "ix:resources"}
            or name.startswith(("xbrli:", "xbrldi:", "link:"))
        ):
            tag.decompose()
            continue
        if name not in ALLOWED_TAGS:
            tag.unwrap()
            continue
        attrs: dict[str, str] = {}
        for key in ("id", "title"):
            value = tag.get(key)
            if isinstance(value, str):
                attrs[key] = value
        if name in {"td", "th", "col"}:
            for key in ("colspan", "rowspan", "span"):
                value = str(tag.get(key, ""))
                if re.fullmatch(r"[1-9]\d{0,3}", value):
                    attrs[key] = value
        if name == "a":
            href = tag.get("href")
            if isinstance(href, str) and href.startswith("#"):
                attrs["href"] = href
        safe_style = _clean_style(style)
        if safe_style:
            attrs["style"] = safe_style
        tag.attrs.clear()
        tag.attrs.update(attrs)
    return str(soup)


def display_text(html: str) -> str:
    """Retain block boundaries and table cell delimiters, without splitting inline numbers."""
    soup = BeautifulSoup(html, "html.parser")

    def visit(node: Any) -> str:
        if isinstance(node, NavigableString):
            return str(node).replace("\xa0", " ")
        content = "".join(visit(child) for child in node.children)
        if node.name in {"td", "th"}:
            return re.sub(r"\s+", " ", content).strip() + "\t"
        if node.name in BLOCK_TAGS:
            return "\n" + content + "\n"
        return content

    lines = []
    for line in visit(soup).splitlines():
        line = re.sub(r"[^\S\t]+", " ", line).strip()
        if line:
            lines.append(line)
    return "\n".join(lines)


def _inline_date_text(soup: BeautifulSoup, element: Tag) -> str:
    parts = [element.get_text()]
    seen = set()
    while continuation_id := element.get("continuedat"):
        if continuation_id in seen:
            raise ValueError("Cyclic Inline XBRL filing date continuation")
        seen.add(continuation_id)
        matches = soup.find_all(id=continuation_id, limit=2)
        if len(matches) != 1 or matches[0].name != "ix:continuation":
            raise ValueError("Invalid Inline XBRL filing date continuation")
        element = matches[0]
        parts.append(element.get_text())
    return "".join(parts)


def _registrant_comparison_name(name: str, *, corroborated: bool = False) -> str:
    normalized = " ".join(name.casefold().split()).replace(" & ", " and ")
    if corroborated:
        normalized = re.sub(r"\bco\.?(?= of )", "company", normalized)
    return re.sub(r" co\.?$", " company", normalized)


def _filing_number_parts(value: str | None) -> tuple[str, str] | None:
    if not isinstance(value, str):
        return None
    match = re.fullmatch(r"([0-9]+)-([0-9]+)", value.strip())
    if match:
        prefix, suffix = match.groups()
        return prefix.lstrip("0") or "0", suffix.lstrip("0") or "0"
    return None


def _file_number_context(soup: BeautifulSoup, meta: FilingMetadata) -> str | None:
    expected = _filing_number_parts(meta.file_number)
    if expected is None or not is_sec_filing_document_url(meta.cik, meta.accession_no, meta.source_url):
        return None
    tags = soup.find_all(
        "ix:nonnumeric", attrs={"name": re.compile(r"^dei:EntityFileNumber$", re.IGNORECASE)}
    )
    matches = [tag for tag in tags if _filing_number_parts(tag.get_text()) == expected]
    if len(matches) != 1:
        return None
    context = matches[0].get("contextref")
    if context and sum(tag.get("contextref") == context for tag in tags) == 1:
        return context
    return None


def _verified_erp_original_cik(
    soup: BeautifulSoup, meta: FilingMetadata, declarations: list[Tag],
    lead_context: str, member_context: str,
) -> bool:
    if _file_number_context(soup, meta) != member_context or len(declarations) != 2:
        return False
    declared = {tag.get("contextref"): tag for tag in declarations if tag.name == "ix:nonnumeric"}
    member_tag = declared.get(member_context)
    lead_tag = declared.get(lead_context)
    if member_tag is None or lead_tag is None:
        return False
    if (
        member_tag.get_text(strip=True) != "0001364169"
        or member_tag.find_parent("ix:hidden") is None
        or lead_tag.get_text(strip=True) != "0000906107"
    ):
        return False
    contexts = soup.find_all(id=member_context, limit=2)
    if len(contexts) != 1 or contexts[0].name != "xbrli:context":
        return False
    identifiers = contexts[0].find_all("xbrli:identifier")
    axes = contexts[0].find_all("xbrldi:explicitmember", dimension="dei:LegalEntityAxis")
    names = soup.find_all(
        "ix:nonnumeric", attrs={"name": "dei:EntityRegistrantName", "contextref": member_context}
    )
    return (
        len(identifiers) == 1
        and identifiers[0].get("scheme") == "http://www.sec.gov/CIK"
        and identifiers[0].get_text(strip=True) == "0000906107"
        and len(axes) == 1
        and axes[0].get_text(strip=True) == "eqr:ErpOperatingLimitedPartnershipMember"
        and len(names) == 1
        and _registrant_comparison_name(names[0].get_text()) == "erp operating limited partnership"
    )


def _verified_spire_original_cik(
    soup: BeautifulSoup, meta: FilingMetadata, declarations: list[Tag]
) -> bool:
    if len(declarations) != 1 or _file_number_context(soup, meta) != _SPIRE_ORIGINAL_CONTEXT:
        return False
    declaration = declarations[0]
    return (
        declaration.name == "ix:nonnumeric"
        and declaration.get("contextref") == _SPIRE_ORIGINAL_CONTEXT
        and declaration.get_text(strip=True) == "0000057183"
        and declaration.find_parent("ix:hidden") is not None
    )


def _named_co_filer_contexts(
    soup: BeautifulSoup, meta: FilingMetadata, issuer_contexts: dict[str, set[str]]
) -> set[str]:
    source = urlsplit(meta.source_url or "")
    accession = meta.accession_no.replace("-", "")
    prefix = f"/Archives/edgar/data/{int(meta.cik)}/{accession}/"
    if source.scheme != "https" or source.netloc not in {"www.sec.gov", "sec.gov"}:
        return set()
    if not source.path.startswith(prefix) or not source.path.removeprefix(prefix):
        return set()

    expected_name = _registrant_comparison_name(meta.name)
    if not expected_name:
        return set()
    matched = set()
    file_number_context = _file_number_context(soup, meta)
    corroborated_name = _registrant_comparison_name(meta.name, corroborated=True)
    for name in soup.find_all(attrs={"name": re.compile("^dei:EntityRegistrantName$", re.IGNORECASE)}):
        context_id = name.get("contextref")
        if not context_id or (context_id in issuer_contexts and context_id != file_number_context):
            continue
        corroborated = context_id == file_number_context
        expected = corroborated_name if corroborated else expected_name
        if _registrant_comparison_name(name.get_text(), corroborated=corroborated) != expected:
            continue
        contexts = soup.find_all(id=context_id, limit=2)
        if len(contexts) != 1 or contexts[0].name != "xbrli:context":
            continue
        axis = contexts[0].find("xbrldi:explicitmember", dimension="dei:LegalEntityAxis")
        if axis and axis.get_text(strip=True):
            matched.add(context_id)
    return matched


def _cover_identifies_untagged_co_filer(
    soup: BeautifulSoup, meta: FilingMetadata, issuer_contexts: dict[str, set[str]]
) -> bool:
    if meta.form_type not in {"8-K", "8-K/A"} or len(issuer_contexts) != 1:
        return False
    if not is_sec_filing_document_url(meta.cik, meta.accession_no, meta.source_url):
        return False
    requested = (_registrant_comparison_name(meta.name), _filing_number_parts(meta.file_number))
    if not all(requested):
        return False
    (context,) = issuer_contexts
    if len(issuer_contexts[context]) != 1:
        return False
    tagged = {}
    for key in ("EntityRegistrantName", "EntityFileNumber"):
        matches = soup.find_all("ix:nonnumeric", attrs={
            "name": re.compile(f"^dei:{key}$", re.IGNORECASE),
            "contextref": context,
        })
        if len(matches) != 1:
            return False
        tagged[key] = matches[0].get_text(" ", strip=True)
    other = (
        _registrant_comparison_name(tagged["EntityRegistrantName"]),
        _filing_number_parts(tagged["EntityFileNumber"]),
    )
    if not all(other) or requested[0] == other[0] or requested[1] == other[1]:
        return False

    visible = BeautifulSoup(sanitize_html(str(soup.body or soup)), "html.parser")
    covers = []
    for table in visible.find_all("table"):
        if not re.search(r"\bcommission file number\b", table.get_text(" ", strip=True), re.IGNORECASE):
            continue
        rows = []
        for row in table.find_all("tr"):
            if row.find_parent("table") is not table:
                continue
            cells = [text for cell in row.find_all("td", recursive=False)
                     if (text := cell.get_text(" ", strip=True))]
            if len(cells) >= 2:
                rows.append((_registrant_comparison_name(cells[0].strip("()")), _filing_number_parts(cells[1])))
        if requested in rows or other in rows:
            covers.append(rows)
    return len(covers) == 1 and covers[0].count(requested) == covers[0].count(other) == 1


def current_report_cover_date(text: str) -> str | None:
    cover = " ".join(text.split())
    dates = _CURRENT_REPORT_DATE_AFTER_LABEL.findall(cover)
    dates.extend(_CURRENT_REPORT_DATE_BEFORE_LABEL.findall(cover))
    return normalize_filing_date(dates[0]) if len(dates) == 1 else None


def is_sec_filing_document_url(cik: str, accession_no: str, source_url: str | None) -> bool:
    if (
        not source_url or not re.fullmatch(r"[0-9]{10}", cik)
        or not re.fullmatch(r"[0-9]{10}-[0-9]{2}-[0-9]{6}", accession_no)
    ):
        return False
    source = urlsplit(source_url)
    prefix = f"/Archives/edgar/data/{int(cik)}/{accession_no.replace('-', '')}/"
    filename = source.path.removeprefix(prefix)
    return (
        source.scheme == "https" and source.netloc in {"www.sec.gov", "sec.gov"}
        and source.path.startswith(prefix)
        and re.fullmatch(r"[A-Za-z0-9_.-]+\.html?", filename, flags=re.IGNORECASE) is not None
        and not source.query and not source.fragment
    )


def _document_period_date_tags(soup: BeautifulSoup) -> list[Tag]:
    return soup.find_all(
        "ix:nonnumeric", attrs={"name": re.compile(r"^dei:DocumentPeriodEndDate$", re.IGNORECASE)}
    )


def _date_tag_context_matches(
    soup: BeautifulSoup, tag: Tag, cik: str, start_date: str, report_date: str
) -> bool:
    context_ref = tag.get("contextref")
    contexts = soup.find_all(id=context_ref, limit=2) if context_ref else []
    if len(contexts) != 1 or contexts[0].name != "xbrli:context":
        return False
    context = contexts[0]
    entities = context.find_all("xbrli:entity", recursive=False)
    periods = context.find_all("xbrli:period", recursive=False)
    if len(entities) != 1 or len(periods) != 1 or context.find(["xbrli:segment", "xbrli:scenario"]):
        return False
    identifiers = entities[0].find_all("xbrli:identifier", recursive=False)
    if len(identifiers) != 1 or identifiers[0].get("scheme") not in {
        "http://www.sec.gov/CIK", "https://www.sec.gov/CIK"
    }:
        return False
    period = periods[0].find_all(True, recursive=False)
    return (
        identifiers[0].get_text(strip=True).zfill(10) == cik
        and [tag.name for tag in period] == ["xbrli:startdate", "xbrli:enddate"]
        and [tag.get_text(strip=True) for tag in period] == [start_date, report_date]
    )


def _document_period_context_matches(
    source_html: str, cik: str, event_date: str, start_date: str, report_date: str
) -> bool:
    soup = BeautifulSoup(source_html, "html.parser")
    dates = _document_period_date_tags(soup)
    return (
        len(dates) == 1
        and normalize_filing_date(_inline_date_text(soup, dates[0])) == event_date
        and _date_tag_context_matches(soup, dates[0], cik, start_date, report_date)
    )


def _is_trailing_signature_date(tag: Tag, report_date: str) -> bool:
    row = tag.find_parent("tr")
    table = tag.find_parent("table")
    if row is None or table is None:
        return False
    cells = row.find_all("td", recursive=False)
    if (
        len(cells) < 3
        or cells[1] is not tag.find_parent("td")
        or display_text(sanitize_html(str(cells[0]))).casefold() != "date:"
        or normalize_filing_date(display_text(sanitize_html(str(cells[1])))) != report_date
        or not any(display_text(sanitize_html(str(cell))).startswith("/s/ ") for cell in cells[2:])
    ):
        return False
    # The table can be a direct body child or wrapped in a layout block.
    block = table
    while block.parent is not None and block.parent.name != "body":
        block = block.parent
    if block.parent is None or display_text(sanitize_html(str(row))) not in display_text(
        sanitize_html(str(block))
    ):
        return False
    for sibling in block.next_siblings:
        if _CURRENT_REPORT_ITEM.match(display_text(sanitize_html(str(sibling)))):
            return False
    for sibling in block.previous_siblings:
        text = display_text(sanitize_html(str(sibling)))
        if text.casefold() in {"signature", "signatures"}:
            return True
        if _CURRENT_REPORT_ITEM.match(text):
            return False
    return False


def _document_period_signature_matches(
    source_html: str, cik: str, event_date: str, report_date: str
) -> bool:
    soup = BeautifulSoup(source_html, "html.parser")
    tags = _document_period_date_tags(soup)
    if len(tags) != 2:
        return False
    dates = {normalize_filing_date(_inline_date_text(soup, tag)): tag for tag in tags}
    return (
        dates.keys() == {event_date, report_date}
        and _date_tag_context_matches(soup, dates[event_date], cik, event_date, event_date)
        and _date_tag_context_matches(soup, dates[report_date], cik, report_date, report_date)
        and _is_trailing_signature_date(dates[report_date], report_date)
    )


def _edgar_acceptance_eastern(timestamp: str | None) -> datetime | None:
    if not isinstance(timestamp, str):
        return None
    try:
        accepted = datetime.fromisoformat(timestamp)
    except ValueError:
        return None
    if accepted.tzinfo is None:
        return None
    return accepted.astimezone(ZoneInfo("America/New_York"))


def _accepted_after_edgar_cutoff(timestamp: str | None, report_date: str) -> bool:
    eastern = _edgar_acceptance_eastern(timestamp)
    if eastern is None:
        return False
    return eastern.date().isoformat() == report_date and time(17, 30) < eastern.time() <= time(22)


def matches_8k_report_dates(
    source_dates: set[str],
    *,
    cik: str,
    accession_no: str,
    form: str,
    filing_date: str | None,
    report_date: str | None,
    source_url: str | None,
    source_html: str | None = None,
    accepted_at: str | None = None,
) -> bool:
    """Validate EDGAR current reports whose event and reporting period differ."""
    if form not in {"8-K", "8-K/A"} or not filing_date or not report_date:
        return False
    if not is_sec_filing_document_url(cik, accession_no, source_url):
        return False
    dual_dates = len(source_dates) == 2 and report_date in source_dates
    event_dates = source_dates - {report_date} if dual_dates else source_dates
    if len(event_dates) != 1:
        return False
    event_date = next(iter(event_dates))
    if not all(
        isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value)
        for value in (event_date, filing_date, report_date)
    ):
        return False
    try:
        event, filed, period = map(datetime.fromisoformat, (event_date, filing_date, report_date))
    except ValueError:
        return False
    late_acceptance = event < period < filed and _accepted_after_edgar_cutoff(accepted_at, report_date)
    if dual_dates:
        return (
            late_acceptance
            and bool(source_html)
            and current_report_cover_date(display_text(sanitize_html(source_html))) == event_date
            and _document_period_signature_matches(source_html, cik, event_date, report_date)
        )
    if period == filed:
        return event < filed
    accepted = _edgar_acceptance_eastern(accepted_at)
    accepted_on_filing_day = accepted is not None and accepted.date() == filed.date()
    delayed_filing = period < event < filed and accepted_on_filing_day
    spanning_period = event < period < filed and accepted_on_filing_day
    if not source_html or not (late_acceptance or delayed_filing or spanning_period or event == filed and period < event):
        return False

    visible = " ".join(display_text(sanitize_html(source_html)).split())
    if current_report_cover_date(visible) != event_date:
        return False
    start_date = event_date if spanning_period else report_date
    if late_acceptance or _document_period_context_matches(source_html, cik, event_date, start_date, report_date):
        return True
    if delayed_filing or spanning_period:
        return False
    headers = list(_CURRENT_REPORT_ITEM.finditer(visible))
    for start, following in zip(headers, [*headers[1:], None], strict=True):
        if start.groups() != ("2", "02"):
            continue
        statement = visible[start.end() : following.start() if following else len(visible)]
        if earnings_period := _EARNINGS_PERIOD_END.search(statement):
            return normalize_filing_date(earnings_period.group(1)) == report_date
    return False


def normalize_filing_date(text: str) -> str:
    value = " ".join(text.split())
    value = re.sub(r"^([A-Za-z]+\.?)(?:\s*,\s*)?(?=\d)", r"\1 ", value)
    # SEC cover pages may use punctuated English month abbreviations.
    value = re.sub(r"\bSept(?=\.? )", "Sep", value, flags=re.IGNORECASE)
    value = re.sub(
        r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\.(?= )",
        r"\1", value, flags=re.IGNORECASE,
    )
    value = re.sub(r"\b(\d{1,2})(?:st|nd|rd|th)\b", r"\1", value, flags=re.IGNORECASE)
    value = re.sub(r"\s*,\s*", ", ", value)
    for pattern in (
        "%Y-%m-%d", "%B %d, %Y", "%b %d, %Y", "%B %d. %Y", "%b %d. %Y", "%B %d %Y", "%b %d %Y",
        "%d %B %Y", "%d %b %Y", "%m/%d/%Y", "%m/%d/%y",
    ):
        try:
            return datetime.strptime(value, pattern).date().isoformat()
        except ValueError:
            continue
    return value


def _validate_document_identity(
    soup: BeautifulSoup,
    meta: FilingMetadata,
    *,
    required: bool = True,
    pinned_source_period_date: str | None = None,
    pinned_erp_contexts: tuple[str, str] | None = None,
    pinned_spire_original: bool = False,
) -> None:
    cik_key = "dei:entitycentralindexkey"
    expected = {
        cik_key: meta.cik,
        "dei:documenttype": meta.form_type,
        "dei:documentperiodenddate": meta.report_date,
    }
    declarations: dict[str, list[Tag]] = {key: [] for key in expected}
    for element in soup.find_all(attrs={"name": re.compile(
        r"^dei:(?:EntityCentralIndexKey|DocumentType|DocumentPeriodEndDate)$", re.IGNORECASE
    )}):
        declarations[element["name"].casefold()].append(element)
    if pinned_erp_contexts and not _verified_erp_original_cik(soup, meta, declarations[cik_key], *pinned_erp_contexts):
        raise ValueError(f"Metadata does not match source {cik_key}")
    if pinned_spire_original and not _verified_spire_original_cik(soup, meta, declarations[cik_key]):
        raise ValueError(f"Metadata does not match source {cik_key}")
    pinned_lead_context = _SPIRE_ORIGINAL_CONTEXT if pinned_spire_original else None
    if pinned_erp_contexts:
        pinned_lead_context = pinned_erp_contexts[0]
    issuer_contexts: dict[str, set[str]] = {}
    for element in declarations[cik_key]:
        context = element.get("contextref", "")
        if context:
            issuer_contexts.setdefault(context, set()).add(element.get_text(strip=True).zfill(10))
    co_filer_contexts = {context for context, ciks in issuer_contexts.items() if meta.cik not in ciks}
    named_co_filer_contexts: set[str] = set()
    cover_co_filer = False
    if issuer_contexts and all(meta.cik not in ciks for ciks in issuer_contexts.values()):
        named_co_filer_contexts = _named_co_filer_contexts(soup, meta, issuer_contexts)
        cover_co_filer = not named_co_filer_contexts and _cover_identifies_untagged_co_filer(
            soup, meta, issuer_contexts
        )
    for key, expected_value in expected.items():
        if pinned_lead_context and key == cik_key:
            continue
        if not expected_value and not required:
            continue
        elements = declarations[key]
        if pinned_lead_context:
            # The verified joint original supplies its form and report date in the common context.
            elements = [element for element in elements if element.get("contextref") == pinned_lead_context]
        elif key != cik_key:
            if named_co_filer_contexts or cover_co_filer:
                contexts = named_co_filer_contexts or set(issuer_contexts)
                scoped = [element for element in elements if element.get("contextref") in contexts]
                elements = scoped or elements
            else:
                elements = [element for element in elements if element.get("contextref") not in co_filer_contexts]
        elif named_co_filer_contexts or cover_co_filer:
            continue
        if not elements:
            if required or pinned_lead_context:
                raise ValueError(f"Missing source identity: {key}")
            continue
        if key.endswith("documentperiodenddate"):
            values = {normalize_filing_date(_inline_date_text(soup, element)) for element in elements}
        else:
            values = {" ".join(element.get_text().split()) for element in elements}
        if key == cik_key:
            values = {value.zfill(10) for value in values}
        acceptable = {expected_value}
        identity_mismatch = values.isdisjoint(acceptable) or (
            not required and key != cik_key and not values <= acceptable
        )
        if key == "dei:documentperiodenddate" and identity_mismatch:
            if pinned_source_period_date is not None and values == {pinned_source_period_date}:
                continue
            # The exception depends on a declared issuer and document type.
            explicit_issuer = any(
                element.get_text(strip=True).zfill(10) == meta.cik
                for element in declarations[cik_key]
            )
            explicit_form = any(
                element.get("contextref") not in co_filer_contexts
                for element in declarations["dei:documenttype"]
            )
            if explicit_issuer and explicit_form and matches_8k_report_dates(
                values,
                cik=meta.cik,
                accession_no=meta.accession_no,
                form=meta.form_type,
                filing_date=meta.filing_date,
                report_date=meta.report_date,
                source_url=meta.source_url,
                source_html=str(soup),
                accepted_at=meta.accepted_at,
            ):
                continue
        if key.endswith("documenttype") and meta.form_type.endswith("/A"):
            acceptable.add(meta.form_type.removesuffix("/A"))
        if values.isdisjoint(acceptable) or (not required and key != cik_key and not values <= acceptable):
            raise ValueError(f"Metadata does not match source {key}")


def _body_blocks(soup: BeautifulSoup) -> list[Tag | NavigableString]:
    if soup.body is None:
        raise ValueError("Expected an HTML body")
    # XBRL wrappers may surround whole stretches of visible body content.
    for tag in list(soup.body.find_all(True)):
        if (
            tag.name
            and tag.name.startswith("ix:")
            and tag.name
            not in {"ix:header", "ix:hidden", "ix:references", "ix:resources"}
        ):
            tag.unwrap()
    return [
        node for node in soup.body.children if isinstance(node, (Tag, NavigableString))
    ]


def _item_boundaries(
    blocks: list[Tag | NavigableString], expected_codes: tuple[str, ...] | None
) -> list[tuple[int, str, str]]:
    boundaries = []
    for index, block in enumerate(blocks):
        if not isinstance(block, Tag):
            continue
        text = " ".join(block.get_text(" ", strip=True).split())
        match = ITEM_HEADER.fullmatch(text) if len(text) < 220 else None
        if match is None or block.find("a", href=True):
            continue
        code, title = match.group(1).replace(".", "").upper(), match.group(2)
        if code not in ITEM_CODES:
            continue
        boundaries.append((index, code, title))
    codes = [boundary[1] for boundary in boundaries]
    if (
        not codes
        or codes[0] != "1"
        or len(set(codes)) != len(codes)
        or codes != sorted(codes, key=ITEM_CODES.index)
    ):
        raise ValueError(f"Missing, duplicate or out-of-order Item boundaries: {codes}")
    if expected_codes is not None and tuple(codes) != expected_codes:
        raise ValueError(
            f"Incomplete sample Item boundaries: expected {list(expected_codes)}, found {codes}"
        )
    return boundaries



def _linked_item_boundaries(
    soup: BeautifulSoup, expected_codes: tuple[str, ...]
) -> tuple[list[Tag | NavigableString], list[tuple[int, str, str]]]:
    """Resolve an ordered filing TOC against unique in-document anchors."""
    code_pattern = re.compile(r"^Item\s+(\d{1,2}[A-C]?)\s*[.:]", re.IGNORECASE)
    table_entries = []
    for table in soup.find_all("table"):
        entries = []
        for row in table.find_all("tr"):
            if row.find_parent("table") is not table:
                continue
            match = code_pattern.match(" ".join(row.get_text(" ", strip=True).split()))
            if not match:
                continue
            links = {
                link["href"][1:]: " ".join(link.get_text(" ", strip=True).split())
                for link in reversed(row.find_all("a", href=True))
                if link["href"].startswith("#") and link.get_text(strip=True)
            }
            if len(links) != 1:
                continue
            href, title = next(iter(links.items()))
            entries.append((match[1].upper(), href, title))
        if tuple(code for code, _, _ in entries) == expected_codes:
            table_entries.append((table, entries))
    if len(table_entries) != 1:
        raise ValueError("Expected one complete, unambiguous linked Item table of contents")
    table, entries = table_entries[0]
    targets = []
    for code, fragment, title in entries:
        matches = soup.find_all(id=fragment, limit=2)
        if len(matches) != 1 or table in matches[0].parents or not title or title.isdecimal():
            raise ValueError(f"Unresolvable linked Item {code} anchor")
        target = matches[0]
        if any(parent.name not in {"div", "section", "article", "body", "html", "[document]"}
               for parent in target.parents):
            raise ValueError(f"Unsupported linked Item {code} anchor nesting")
        targets.append((target, code, title))
    for target, _, _ in targets:
        while target.parent is not soup.body:
            target.parent.unwrap()
    blocks = _body_blocks(soup)
    indices = {id(block): index for index, block in enumerate(blocks)}
    anchors = [indices[id(target)] for target, _, _ in targets]
    boundaries = []
    for anchor, (_, code, title) in zip(anchors, targets, strict=True):
        stop = next((index for index in anchors if index > anchor), len(blocks))
        heading = next((
            index for index in range(anchor, stop)
            if isinstance(blocks[index], Tag)
            and (heading_text := " ".join(blocks[index].get_text(" ", strip=True).split()))
            and len(heading_text) <= 250
            and (heading_code := code_pattern.match(heading_text))
            and heading_code[1].upper() == code
        ), anchor)
        boundaries.append((heading, code, title))
    positions = [index for index, _, _ in boundaries]
    if len(set(positions)) != len(positions) or positions != sorted(positions):
        raise ValueError("Linked Item anchors are duplicated or out of document order")
    return blocks, boundaries


def _node(label: str, node_id: str, props: dict[str, Any]) -> dict[str, Any]:
    return {
        "labels": [label],
        "key": {"id": node_id},
        "properties": {"id": node_id, **props},
    }


def _relation(kind: str, start: dict[str, Any], end: dict[str, Any]) -> dict[str, Any]:
    def reference(node: dict[str, Any]) -> dict[str, Any]:
        return {"labels": node["labels"], "key": node["key"]}

    return {
        "type": kind,
        "start": reference(start),
        "end": reference(end),
        "properties": {},
    }


def parse_document(
    raw: bytes, meta: FilingMetadata, *, expected_codes: tuple[str, ...] | None = None,
    linked_toc_fallback: bool = False,
) -> dict[str, Any]:
    """Return model-1 graph payload and coverage evidence for one validated 10-K."""
    meta.validate()
    if meta.form_type != "10-K":
        raise ValueError("The strict annual document parser requires 10-K")
    soup = BeautifulSoup(raw.decode("utf-8", errors="strict"), "html.parser")
    _validate_document_identity(soup, meta)
    blocks = _body_blocks(soup)
    try:
        boundaries = _item_boundaries(blocks, expected_codes)
    except ValueError:
        if not linked_toc_fallback or expected_codes is None:
            raise
        blocks, boundaries = _linked_item_boundaries(soup, expected_codes)
    return _document_graph(
        raw, meta, blocks, [(index, _annual_part(code), code, title) for index, code, title in boundaries],
        coverage_policy=ANNUAL_COVERAGE,
    )


def parse_filing_document(raw: bytes, meta: FilingMetadata) -> dict[str, Any]:
    """Structure a primary document received from the filing store, including older layouts."""
    meta.validate()
    soup = BeautifulSoup(raw.decode("utf-8", errors="strict"), "html.parser")
    metadata_key = (
        meta.cik, meta.accession_no, meta.source_url, meta.form_type, meta.report_date, meta.filing_date
    )
    pinned_source_period_date = None
    if period_exception := _PINNED_SOURCE_PERIOD_DATES.get(metadata_key):
        source_digest, source_period_date = period_exception
        if sha256(raw) == source_digest:
            pinned_source_period_date = source_period_date
    pinned_erp_contexts = None
    if erp_exception := _PINNED_ERP_ORIGINALS.get(metadata_key):
        source_digest, lead_context, member_context = erp_exception
        if _filing_number_parts(meta.file_number) == ("0", "24920") and sha256(raw) == source_digest:
            pinned_erp_contexts = (lead_context, member_context)
    pinned_spire_original = (
        metadata_key == _SPIRE_ORIGINAL_METADATA
        and _filing_number_parts(meta.file_number) == ("1", "16681")
        and sha256(raw) == _SPIRE_ORIGINAL_SHA256
    )
    _validate_document_identity(
        soup,
        meta,
        required=False,
        pinned_source_period_date=pinned_source_period_date,
        pinned_erp_contexts=pinned_erp_contexts,
        pinned_spire_original=pinned_spire_original,
    )
    if soup.head is not None:
        soup.head.decompose()
    blocks = _body_blocks(soup) if soup.body is not None else list((soup.html or soup).children)
    if meta.form_type == "10-K" and soup.body is not None:
        try:
            annual = _item_boundaries(blocks, ITEM_CODES)
        except ValueError:
            pass
        else:
            return _document_graph(
                raw, meta, blocks,
                [(index, _annual_part(code), code, title) for index, code, title in annual],
                coverage_policy=ANNUAL_COVERAGE,
            )

    form = meta.form_type.removesuffix("/A")
    blocks = _unwrap_reporting_sections(blocks, form)
    boundaries = _reported_item_boundaries(blocks, form)
    if not boundaries:
        boundaries = [(0, "DOCUMENT", "BODY", "Primary filing document")]
    elif boundaries[0][0] and display_text(
        sanitize_html("".join(str(block) for block in blocks[: boundaries[0][0]]))
    ):
        boundaries.insert(0, (0, "DOCUMENT", "PREAMBLE", "Filing preamble"))
    return _document_graph(
        raw, meta, blocks, boundaries,
        coverage_policy="Reported Item boundaries retained where unambiguous; otherwise preserve the primary document body together. Visible preamble retained.",
    )


def structure_scanned_filing(
    raw: bytes, meta: FilingMetadata, pages: list[ScannedPage]
) -> dict[str, Any]:
    meta.validate()
    if not pages:
        raise NoVisibleFilingText("SEC scanned document has no OCR text")
    html = "".join(f"<pre>{escape(page.text)}</pre>" for page in pages)
    blocks = list(BeautifulSoup(html, "html.parser").children)
    payload = _document_graph(
        raw, meta, blocks,
        [
            (offset, "DOCUMENT", f"PAGE-{page.number:03d}", f"Scanned page {page.number} (OCR)")
            for offset, page in enumerate(pages)
        ],
        coverage_policy="OCR text from the archived scan is retained by source page.",
    )
    items = (node for node in payload["nodes"] if node["labels"] == ["Item"])
    for node, page in zip(items, pages, strict=True):
        node["properties"].update(
            sourceImageUrl=page.image_url,
            sourceImageSha256=page.image_sha256,
            textOrigin="ocr",
        )
    return payload


def _annual_part(code: str) -> str:
    number = int(re.match(r"\d+", code)[0])
    return "I" if number <= 4 else "II" if number <= 9 else "III" if number <= 14 else "IV"


def _heading_text(block: Tag) -> str:
    text = " ".join(block.get_text(" ", strip=True).split())
    return text if len(text) < 220 and not block.find("a", href=True) else ""


def _unwrap_reporting_sections(
    blocks: list[Tag | NavigableString], form: str
) -> list[Tag | NavigableString]:
    """Split layout wrappers with nested headings without flattening table or prose content."""
    layout_tags = {"div", "section", "article", "main"}
    heading_tags = ["div", "p", "h1", "h2", "h3", "h4", "h5", "h6"]
    heading_pattern = FILING_ITEM_HEADER if form == "8-K" else PERIODIC_ITEM_HEADER
    wrappers = set()
    for block in blocks:
        if not isinstance(block, Tag) or block.name not in layout_tags:
            continue
        for node in block.find_all(heading_tags):
            if node.find(heading_tags):
                continue
            text = _heading_text(node)
            if not (
                heading_pattern.fullmatch(text)
                or (form == "10-Q" and PART_HEADER.fullmatch(text))
                or text.upper() == "SIGNATURES"
            ):
                continue
            parents = []
            for parent in node.parents:
                if parent.name not in layout_tags or parent.has_attr("hidden") or re.search(
                    r"display\s*:\s*none|visibility\s*:\s*hidden",
                    parent.get("style", ""), re.IGNORECASE,
                ):
                    break
                parents.append(id(parent))
                if parent is block:
                    wrappers.update(parents)
                    break

    def expand(nodes):
        for node in nodes:
            if id(node) in wrappers:
                yield from expand(node.children)
            else:
                yield node

    return list(expand(blocks))


def _reported_item_boundaries(
    blocks: list[Tag | NavigableString], form: str
) -> list[tuple[int, str, str, str]]:
    boundaries = []
    seen = set()
    current_part = "I"
    part_start = None
    heading_pattern = FILING_ITEM_HEADER if form == "8-K" else PERIODIC_ITEM_HEADER
    for index, block in enumerate(blocks):
        if not isinstance(block, Tag):
            continue
        if block.name == "table" and (form != "8-K" or len(block.find_all("tr", limit=2)) != 1):
            continue
        text = _heading_text(block)
        if form == "10-Q" and (part := PART_HEADER.fullmatch(text)):
            current_part = part[1].upper()
            part_start = index
            continue
        match = heading_pattern.fullmatch(text)
        if not match:
            continue
        code = match[1].upper()
        if form != "8-K":
            code = code.replace(".", "")
        if form == "10-K" and code not in ITEM_CODES:
            continue
        if form == "10-Q" and code not in {"1", "1A", "2", "3", "4", "5", "6"}:
            continue
        if form == "10-K":
            section = _annual_part(code)
        elif form == "10-Q":
            section = "II" if code in {"1A", "5", "6"} else current_part
        else:
            section = "EVENT"
        identity = (section, code)
        if identity in seen:
            return []
        seen.add(identity)
        boundaries.append((part_start if part_start is not None else index, section, code, match[2] or f"Item {code}"))
        part_start = None
    return boundaries


def _document_graph(
    raw: bytes,
    meta: FilingMetadata,
    blocks: list[Tag | NavigableString],
    boundaries: list[tuple[int, str, str, str]],
    *,
    coverage_policy: str,
) -> dict[str, Any]:
    trailing_start = next(
        (
            index
            for index, block in enumerate(blocks)
            if index > boundaries[-1][0]
            and isinstance(block, Tag)
            and block.get_text(" ", strip=True).strip().upper() == "SIGNATURES"
        ),
        len(blocks),
    )
    company_id = f"company:{meta.cik}"
    filing_id = f"filing:{meta.cik}:{meta.accession_no}"
    company = _node(
        "Company",
        company_id,
        {"cik": meta.cik, "name": meta.name, "ticker": meta.ticker},
    )
    filing = _node(
        "Filing",
        filing_id,
        {
            "accessionNo": meta.accession_no,
            "formType": meta.form_type,
            "filingDate": meta.filing_date,
            "reportDate": meta.report_date,
            "sourceUrl": meta.source_url,
            "sourceHash": sha256(raw),
            "parserVersion": PARSER_VERSION,
            "model": "sec-model1",
        },
    )
    nodes = [company, filing]
    relationships = [_relation("FILED", company, filing)]
    summaries = []
    for order, (start, part, code, title) in enumerate(boundaries, 1):
        end = boundaries[order][0] if order < len(boundaries) else trailing_start
        html = sanitize_html("".join(str(block) for block in blocks[start:end]))
        text = display_text(html)
        item = _node(
            "Item",
            f"{filing_id}:item:{part}:{code}",
            {
                "partCode": part,
                "itemCode": code,
                "title": title,
                "order": order,
                "displayHtml": html,
                "text": text,
                "contentHash": sha256(html),
                "parserVersion": PARSER_VERSION,
            },
        )
        nodes.append(item)
        relationships.append(_relation("HAS_ITEM", filing, item))
        summaries.append(
            {
                "partCode": part,
                "itemCode": code,
                "title": title,
                "textCharacters": len(text),
                "htmlBytes": len(html.encode()),
                "tables": html.count("<table"),
                "contentHash": sha256(html),
            }
        )
    if not any(item["textCharacters"] for item in summaries):
        raise NoVisibleFilingText("SEC primary document has no supported visible text")
    excluded_text = display_text(
        sanitize_html("".join(str(block) for block in blocks[: boundaries[0][0]]))
    )
    return {
        "nodes": nodes,
        "relationships": relationships,
        "summary": {
            "ticker": meta.ticker,
            "filingId": filing_id,
            "sourceHash": sha256(raw),
            "parserVersion": PARSER_VERSION,
            "itemCount": len(summaries),
            "items": summaries,
            "excludedBeforeFirstItemCharacters": len(excluded_text),
            "excludedTrailingCharacters": len(
                display_text(
                    sanitize_html(
                        "".join(str(block) for block in blocks[trailing_start:])
                    )
                )
            ),
            "coveragePolicy": coverage_policy,
        },
    }
