"""Audit requested SEC graph evidence using independently fetched EDGAR documents."""

import argparse
import hashlib
import json
import os
import re
from datetime import UTC, date, datetime
from pathlib import Path

import httpx
from dotenv import load_dotenv
from evidence_checks import tables
from lxml import html

_ARCHIVE = re.compile(
    r"https://www\.sec\.gov/Archives/edgar/data/([1-9][0-9]{0,9})/"
    r"([0-9]{18})/([A-Za-z0-9][A-Za-z0-9_.-]*\.html?)"
)
_HEADERS = (
    "기업",
    "언급 주제",
    "공시",
    "회계 기간 종료일",
    "근거 범위",
    "원문 발췌",
    "출처",
)
_PERIOD_HEADER = "보고기간 말·사건일"
_AI = re.compile(r"\b(?:AI|artificial intelligence|machine learning)\b", re.IGNORECASE)
_SAMPLE_TERMS = {
    8: {
        "전력": r"\b(?:power|electricity|electrical distribution)\b",
        "냉각": r"\b(?:cooling|thermal management)\b",
    },
    9: {
        "HBM": r"\b(?:HBM\w*|high[ -]bandwidth memory)\b",
        "반도체 제조 장비": r"\b(?:semiconductor manufacturing equipment|wafer fabrication equipment)\b",
    },
}


def _audit_rows(document):
    for headers, rows in tables(document.get("program") or ""):
        # Preserve archived captures from before 8-K exhibits were introduced.
        normalized = [
            "회계 기간 종료일" if header == _PERIOD_HEADER else header
            for header in headers
        ]
        if all(header in normalized for header in _HEADERS):
            for row in rows:
                if all(normalized.index(header) < len(row) for header in _HEADERS):
                    selected = {
                        header: row[normalized.index(header)] for header in _HEADERS
                    }
                    yield {
                        header: field if isinstance(field, str) else ""
                        for header, field in selected.items()
                    }


def _normalized(text):
    return re.sub(r" +([.,;!?])", r"\1", " ".join(text.split())).casefold()


def _name(text):
    return "".join(c for c in text.casefold() if c.isalnum())


def _issuer_matches(label, reference):
    parts = label.split("  (", 1)
    names = {
        reference["name"],
        *(former["name"] for former in reference.get("formerNames", [])),
    }
    if _name(parts[0]) not in {_name(name) for name in names}:
        return False
    if len(parts) == 2:
        return bool(
            set(re.split(r"[,\s]+", parts[1].rstrip(")"))) & set(reference["tickers"])
        )
    return True


def _ordered_dates(earlier, later):
    try:
        return date.fromisoformat(earlier) <= date.fromisoformat(later)
    except (TypeError, ValueError):
        return False


def _find_source_excerpt(quote, body):
    """Use source-side word boundaries and retain only source text."""
    needle = _normalized(quote)
    if len(needle) < 30 or needle[-1] not in ".!?":
        return None
    match = re.search(r"(?<!\w)" + re.escape(needle) + r"(?!\w)", body)
    if match is None:
        return None
    return match.group()


def _exhibit_type(client, cik, accession, number, filename):
    index = client.get(
        f"https://www.sec.gov/Archives/edgar/data/{cik}/{accession}/{number}-index.htm"
    )
    index.raise_for_status()
    if len(index.content) > 2_000_000:
        return None
    node = html.fromstring(index.content)
    for row in node.xpath("//table[contains(@summary,'Document Format Files')]//tr"):
        cells = row.xpath("./td")
        if len(cells) < 4:
            continue
        doc_link = cells[2].xpath("./a/@href")
        kind = cells[3].text_content().strip()
        if doc_link == [
            f"/Archives/edgar/data/{cik}/{accession}/{filename}"
        ] and re.fullmatch(r"EX-99(?:\.\d{1,2})?", kind):
            return kind
    return None


def collect_graph_references(i, document, client, *, retrieved_at=None):
    records = {}
    submissions = {}
    errors = {}
    for row in _audit_rows(document):
        link = row["출처"]
        parsed = _ARCHIVE.fullmatch(link) if isinstance(link, str) else None
        if not parsed:
            continue
        if link in records:
            record = records[link]
            source_text = record.pop("_body")
        else:
            cik, accession, filename = parsed.groups()
            number = f"{accession[:10]}-{accession[10:12]}-{accession[12:]}"
            try:
                if cik not in submissions:
                    metadata = client.get(
                        f"https://data.sec.gov/submissions/CIK{int(cik):010}.json"
                    )
                    metadata.raise_for_status()
                    submissions[cik] = metadata.json()
                details = submissions[cik]
                recent = details["filings"]["recent"]
                index = recent["accessionNumber"].index(number)
                exhibit = None
                if recent["primaryDocument"][index] != filename:
                    if recent["form"][index] == "8-K":
                        exhibit = _exhibit_type(
                            client, cik, accession, number, filename
                        )
                    if not exhibit:
                        errors[link] = (
                            "SEC submissions and filing index do not identify this as the primary document or an EX-99 attachment"
                        )
                        continue
                response = client.get(link)
                response.raise_for_status()
                if len(response.content) > 15_000_000:
                    errors[link] = "official document exceeds audit byte limit"
                    continue
                node = html.fromstring(
                    response.content, parser=html.HTMLParser(encoding="utf-8")
                )
                for hidden in node.xpath(
                    "//script|//style|//*[name()='ix:header' or name()='ix:hidden']"
                ):
                    hidden.drop_tree()
                source_text = _normalized(" ".join(node.itertext()))
                record = {
                    "name": details["name"],
                    "tickers": details["tickers"],
                    "formerNames": details.get("formerNames", []),
                    "filingDate": recent["filingDate"][index],
                    "reportDate": recent["reportDate"][index],
                    "form": recent["form"][index],
                    "exhibit": exhibit,
                    "accession": number,
                    "archiveSHA256": hashlib.sha256(response.content).hexdigest(),
                    "excerpts": [],
                }
            except (httpx.HTTPError, LookupError, ValueError, TypeError) as error:
                errors[link] = type(error).__name__
                continue
        if excerpt := _find_source_excerpt(row["원문 발췌"], source_text):
            record["excerpts"].append(excerpt)
        record["_body"] = source_text
        records[link] = record
    return {
        "case": i,
        "source": "SEC EDGAR submissions and original primary documents",
        "retrievedAt": retrieved_at or datetime.now(UTC).isoformat(),
        "links": {
            link: {k: v for k, v in record.items() if k != "_body"}
            for link, record in records.items()
        },
        "errors": errors,
    }


def graph_checks(i, document, answer, folder):
    if folder is None or i not in _SAMPLE_TERMS:
        return []
    path = Path(folder) / f"sec-graph-{i}.json"
    if not path.is_file():
        return []
    reference = json.loads(path.read_text())
    records = reference["links"]
    rows = list(_audit_rows(document))
    checks = []

    def check(axis, condition, evidence):
        checks.append({"axis": axis, "pass": bool(condition), "evidence": evidence})

    terms = _SAMPLE_TERMS[i]
    check(
        "fulfillment",
        all(
            any(
                row["언급 주제"] == topic
                and re.search(pattern, row["원문 발췌"], re.IGNORECASE)
                for row in rows
            )
            for topic, pattern in terms.items()
        ),
        "요청 주제별 원문 발췌 포함",
    )
    check(
        "ux",
        bool(rows)
        and all(row["출처"] in answer for row in rows)
        and ("요청별 EDGAR 어휘 그래프" in answer or ("로컬 저장형 EDGAR 어휘 그래프" in answer and "로컬 저장형 EDGAR 어휘 그래프" in document["program"])),
        "답변과 표의 원문 링크 일치 및 저장 또는 요청별 조회 범위 표시",
    )
    for row in rows:
        url = row["출처"]
        if not _ARCHIVE.fullmatch(url):
            check("provenance", False, [row["기업"], url, "허용된 SEC 원문 주소 아님"])
            continue
        if url not in records:
            # A provider read or reference capture can be unavailable. Retain
            # the gap rather than guessing whether the original supports it.
            if not reference.get("errors", {}).get(url):
                check(
                    "provenance", False, [row["기업"], url, "독립 수집한 원문과 불일치"]
                )
            else:
                checks.append(
                    {
                        "axis": "provenance",
                        "pass": None,
                        "evidence": [
                            row["기업"],
                            url,
                            "SEC 원문 독립 조회 미완료",
                            reference["errors"][url],
                        ],
                    }
                )
            continue
        ref = records[url]
        check(
            "provenance",
            _issuer_matches(row["기업"], ref)
            and _normalized(row["원문 발췌"]) in ref["excerpts"],
            [row["기업"], url, "SEC 제출 발행사 및 원문 발췌"],
        )
        check(
            "period",
            row["공시"]
            == (
                ref["form"]
                + (f" / {ref['exhibit']}" if ref.get("exhibit") else "")
                + f" · {ref['filingDate']} 제출"
            )
            and row["회계 기간 종료일"] == ref["reportDate"]
            and _ordered_dates(ref["reportDate"], ref["filingDate"]),
            [url, ref["form"], ref["filingDate"], ref["reportDate"]],
        )
        if i == 8:
            has_ai = bool(_AI.search(row["원문 발췌"]))
            markers = row["근거 범위"]
            if any(
                scope in markers
                for scope in ("같은 문장", "같은 단락", "AI 데이터센터 문맥 미확인")
            ):
                # An archive paragraph can support context even when the two
                # concepts are described in adjacent sentences.
                has_dc = bool(
                    re.search(
                        r"\bdata[ -]?cent(?:er|re)s?\b", row["원문 발췌"], re.IGNORECASE
                    )
                )
                scope_matches = (
                    has_ai and has_dc
                    if "같은 문장" in markers or "같은 단락" in markers
                    else "AI 데이터센터 문맥 미확인" in markers
                )
            else:
                scope_matches = has_ai == ("AI 표현 확인" in markers) and has_ai != (
                    "AI 문맥 미확인" in markers
                )
            excerpt = row["원문 발췌"]
            if re.search(r"^\s*(?:Ltd|Inc|Corp)\.\)", excerpt, re.IGNORECASE):
                scope_matches = False
            if re.search(
                r"data[ -]?cent(?:er|re)s?[^.;!?]{0,60}\b(?:cooling|power distribution|electrical) (?:systems?|products?|units?|equipment)(?: and [\w-]+ (?:systems?|equipment))? (?:for|supporting) (?:artificial intelligence|AI)\b",
                excerpt,
                re.IGNORECASE,
            ):
                scope_matches = scope_matches and "같은 문장" in markers
            check("fulfillment", scope_matches, [row["기업"], "AI 문맥 표기 대조"])
        if i == 9 and "개발 협업 명시" in row["근거 범위"]:
            party = row["근거 범위"].partition("개발 협업 명시 · ")[2].split(" · ")[0]
            check(
                "provenance",
                bool(party)
                and bool(
                    re.search(
                        r"\b(?:collaboration|joint development|co-development|partnership) agreement\b",
                        row["원문 발췌"],
                        re.IGNORECASE,
                    )
                )
                and party.casefold() in row["원문 발췌"].casefold(),
                [url, party, "원문 내 개발 협업과 당사자"],
            )
    return checks


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("captures", type=Path)
    parser.add_argument("folder", type=Path)
    options = parser.parse_args()
    load_dotenv()
    # Candidate values can restrict which official documents to check. Requests
    # are made only to the canonical SEC submissions API and validated SEC archive URLs.
    agent = os.environ["SEC_USER_AGENT"]
    options.folder.mkdir(parents=True, exist_ok=True)
    with httpx.Client(
        headers={"User-Agent": agent}, timeout=12, follow_redirects=False
    ) as client:
        for i in _SAMPLE_TERMS:
            doc = json.loads(
                (options.captures / "cases" / str(i) / "draft.json").read_text()
            )["document"]
            records = collect_graph_references(i, doc, client)
            path = options.folder / f"sec-graph-{i}.json"
            path.write_text(json.dumps(records, ensure_ascii=False, indent=2))
            print(i, len(records["links"]), len(records["errors"]))


if __name__ == "__main__":
    main()
