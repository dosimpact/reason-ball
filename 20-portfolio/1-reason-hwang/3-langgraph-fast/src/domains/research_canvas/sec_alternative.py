"""Bounded, read-only EDGAR full-text fallback. A match is not a graph edge."""

import asyncio
import json
import re
from datetime import date, timedelta

from bs4 import BeautifulSoup

from .data import ResearchCanvasDataError, read_source

_SEARCH = "https://efts.sec.gov/LATEST/search-index"
_TOPICS = (
    (r"전력|power", "전력", '"data center" "power"', r"\bpower\b|electricity"),
    (r"냉각|cooling", "냉각", '"data center" "cooling"', r"\bcooling\b"),
    (r"HBM|고대역폭", "HBM", '"high bandwidth memory"', r"\bHBM\w*\b|high.bandwidth memory"),
    (r"반도체.{0,10}장비|semiconductor manufacturing equipment", "반도체 제조 장비",
     '"semiconductor manufacturing equipment"', r"semiconductor manufacturing equipment"),
)


def _excerpt(html, pattern, require_datacenter):
    soup = BeautifulSoup(re.sub(r"^\s*<\?xml[^>]+>", "", html), "lxml")
    for tag in soup.find_all(["script", "style", "ix:hidden", "ix:header"]):
        tag.decompose()
    text = " ".join(soup.stripped_strings)
    candidates = []
    for sentence in re.split(r"(?<=[.!?])\s+", " ".join(text.split())):
        if not 30 <= len(sentence) <= 560 or not re.search(pattern, sentence, re.IGNORECASE):
            continue
        if require_datacenter and not re.search(r"data[ -]?cent(?:er|re)", sentence, re.IGNORECASE):
            continue
        if not sentence.endswith((".", "!", "?")):
            continue
        candidates.append(sentence)
    return max(candidates, key=lambda s: (bool(re.search(r"\b(we|our|sell|supply|provide|develop)\b", s, re.IGNORECASE)), -len(s)), default=None)


def _search(label, query, pattern, cutoff, forms):
    response = json.loads(read_source(_SEARCH, sec=True, max_bytes=2_000_000, params={
        "q": query, "forms": forms, "dateRange": "custom",
        "startdt": (cutoff - timedelta(days=365)).isoformat(), "enddt": cutoff.isoformat(),
    }))
    found = []
    for hit in response["hits"]["hits"][:5]:
        source = hit["_source"]
        accession, _, document = hit["_id"].partition(":")
        if (source.get("sequence") != 1 or source.get("form") not in forms.split(",")
                or accession != source.get("adsh") or not re.fullmatch(r"\d{10}-\d{2}-\d{6}", accession)
                or not re.fullmatch(r"[\w.-]+\.html?", document, re.IGNORECASE)
                or len(source["ciks"]) != 1 or not source["ciks"][0].isdigit()
                or not cutoff - timedelta(days=365) <= date.fromisoformat(source["file_date"]) <= cutoff):
            continue
        cik = int(source["ciks"][0])
        url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{accession.replace('-', '')}/{document}"
        try:
            html = read_source(url, sec=True, max_bytes=8_000_000)
        except ResearchCanvasDataError:
            continue
        excerpt = _excerpt(html, pattern, "data center" in query)
        if not excerpt:
            continue
        issuer = source["display_names"][0].split("  (CIK")[0][:110]
        if any(row["ticker"] == issuer for row in found):
            continue
        found.append({"ticker": issuer, "form": source["form"], "filingDate": source["file_date"],
                      "filingId": accession, "sourceUrl": url, "evidenceUrl": url,
                      "topic": label, "excerpt": excerpt, "paths": []})
        if len(found) == 2:
            break
    return found


async def filing_alternative(question):
    dates = re.findall(r"\b\d{4}-\d{2}-\d{2}", question)
    try:
        cutoff = min(date.today(), date.fromisoformat(dates[-1])) if dates else date.today()
    except ValueError:
        return [], "요청 기준일을 확인하지 못했습니다."
    forms = ",".join(dict.fromkeys(re.findall(r"\b(?:10-K|10-Q|20-F)\b", question.upper()))) or "10-K,10-Q,20-F"
    topics = [(label, query, pattern) for match, label, query, pattern in _TOPICS if re.search(match, question, re.IGNORECASE)]
    if not topics:
        return [], "원문 대체 검색은 데이터센터 전력·냉각, HBM, 반도체 제조 장비 주제를 지원합니다."

    async def lookup(label, query, pattern):
        try:
            async with asyncio.timeout(24):
                return await asyncio.to_thread(_search, label, query, pattern, cutoff, forms)
        except (ResearchCanvasDataError, TimeoutError, ValueError, KeyError, IndexError, TypeError):
            return []

    groups = await asyncio.gather(*(lookup(*topic) for topic in topics[:2]))
    rows = [row for group in groups for row in group]
    notes = [f"대체 자료는 {cutoff}까지 최근 365일 SEC EDGAR {forms}의 관련도 상위 검색 결과 중 원문 문장이 확인된 표본입니다."]
    for (label, _, _), group in zip(topics, groups):
        issuers = ", ".join(dict.fromkeys(row["ticker"] for row in group))
        notes.append(f"{label} 언급 기업은 {issuers}입니다." if issuers else f"{label} 원문을 확인하지 못했습니다.")
    notes.append("제품·기술 언급만 확인했습니다. 직접 거래 관계와 공급망 의존도는 이 근거로 확정할 수 없습니다.")
    return rows, " ".join(notes)
