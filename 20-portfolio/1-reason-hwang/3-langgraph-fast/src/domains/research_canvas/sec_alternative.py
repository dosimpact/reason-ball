"""Build a bounded vocabulary graph from public SEC documents for a single request."""

import asyncio
import json
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from hashlib import sha256

from bs4 import BeautifulSoup, Comment

from .data import ResearchCanvasDataError, read_source

_SEARCH = "https://efts.sec.gov/LATEST/search-index"
_MAX_TERMS = 3
_MAX_DOCUMENTS_PER_QUERY = 6
_MAX_ROWS_PER_TERM = 3
_DAY = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_FORM = re.compile(r"(?<![A-Z0-9-])(?:10-K|10-Q|20-F)(?![A-Z0-9-])")
_AI = re.compile(r"\b(?:AI|artificial intelligence|machine learning)\b", re.IGNORECASE)
_NEGATED = re.compile(r"\b(?:not|never|no longer|without)\b", re.IGNORECASE)
_NEGATED_OR_UNCERTAIN = re.compile(
    r"\b(?:not|never|no longer|may|might|could|would|potential\w*|plan\w*|expect\w*|"
    r"seek\w*|propose\w*|subject to|non-binding|if)\b",
    re.IGNORECASE,
)
_RISK = re.compile(
    r"\b(?:depend(?:s|ent)?|rel(?:y|ies))\s+(?:heavily\s+|primarily\s+)?(?:on|upon)\b|"
    r"\b(?:single|sole|limited) sources?\b|\b(?:supply|production) (?:shortages?|constraints?)\b|"
    r"\bexceed (?:our |the )?(?:physical |available )?capacity\b",
    re.IGNORECASE,
)
_DEMAND = re.compile(r"\b(?:demand|adoption|growth in spending)\b", re.IGNORECASE)
_ISSUER_SUPPLY = re.compile(
    r"^We (?:develop|manufacture|sell|supply|provide|deliver|offer|produce)\b|"
    r"^We generate revenue (?:primarily )?(?:from|through) (?:sales? of|the sale (?:and service )?of)\b|"
    r"^Our [^.;:]{1,110} (?:provides?|offers?|suppl(?:y|ies)|produces?|manufactures?)\b",
    re.IGNORECASE,
)
_ANONYMOUS_CUSTOMER = re.compile(
    r"^We (?:are (?:the )?production tool of record at|received (?:an|a) order from|"
    r"supply [^.;:]{2,100} to) (?:a|an|one of our) [^.;:]{2,120}\bcustomer\b",
    re.IGNORECASE,
)
_NAMED_PARTY = (
    r"(?P<party>[A-Z][\w&'-]*(?:\s+[A-Z][\w&'-]*){0,9},?\s+"
    r"(?:Inc|Corp|Corporation|Ltd|LLC|PLC|Limited|GmbH|B\.V\.|Co\.?,?\s+Ltd))"
    r"(?=\.|[,;]|$|\s(?:and|for|under|to|through|since|in|on)\b)"
)
_TRADE_PATTERNS = (
    (
        "부품·장비 조달",
        re.compile(
            r"^We (?:purchase|purchased|buy|bought|procure|procured) "
            r"(?P<goods>[^.;:]{2,120}?) from " + _NAMED_PARTY
        ),
    ),
    (
        "부품·장비 공급",
        re.compile(
            r"^We (?:sell|sold|supply|supplied|deliver|delivered) "
            r"(?P<goods>[^.;:]{2,120}?) to " + _NAMED_PARTY
        ),
    ),
)


@dataclass(frozen=True)
class Vocabulary:
    label: str
    search: str
    pattern: str
    trigger: str


# A composable Korean/English search vocabulary. Explicit quoted English phrases
# extend it at request time without any fixed issuer registry.
_VOCABULARY = (
    Vocabulary(
        "데이터센터",
        '"data center" OR "data centers" OR "datacenter"',
        r"\bdata[ -]?cent(?:er|re)s?\b",
        r"데이터\s*센터|\bdata[ -]?cent(?:er|re)s?\b",
    ),
    Vocabulary(
        "전력",
        '"power" OR "electricity"',
        r"\b(?:power|electricity)\b",
        r"전력|\b(?:power|electricity)\b",
    ),
    Vocabulary(
        "냉각",
        '"cooling" OR "thermal management"',
        r"\b(?:cooling|thermal management)\b",
        r"냉각|\b(?:cooling|thermal management)\b",
    ),
    Vocabulary(
        "HBM",
        '"high bandwidth memory" OR "HBM"',
        r"\bHBM\d?\w*\b|\bhigh[ -]bandwidth memory\b",
        r"고대역폭|\bHBM\d?\w*\b|\bhigh[ -]bandwidth memory\b",
    ),
    Vocabulary(
        "반도체 제조 장비",
        '"semiconductor manufacturing equipment" OR "wafer fabrication equipment"',
        r"\b(?:semiconductor manufacturing equipment|wafer fabrication equipment)\b",
        r"반도체.{0,10}장비|\b(?:semiconductor manufacturing equipment|wafer fabrication equipment)\b",
    ),
    Vocabulary(
        "배터리",
        '"battery" OR "batteries"',
        r"\b(?:battery|batteries)\b",
        r"배터리|\b(?:battery|batteries)\b",
    ),
    Vocabulary("리튬", '"lithium"', r"\blithium\b", r"리튬|\blithium\b"),
    Vocabulary(
        "공급망",
        '"supply chain" OR "single source"',
        r"\b(?:supply chain|single source)\b",
        r"공급망|\bsupply chain\b",
    ),
)


def _query_terms(question: str) -> list[tuple[Vocabulary, Vocabulary | None]]:
    known = [
        term for term in _VOCABULARY if re.search(term.trigger, question, re.IGNORECASE)
    ]
    exact = re.findall(r'["“]([a-zA-Z][a-zA-Z0-9 -]{1,59})["”]', question)
    added = []
    for phrase in dict.fromkeys(exact):
        if not any(re.fullmatch(term.pattern, phrase, re.IGNORECASE) for term in known):
            pattern = r"\b" + re.escape(phrase) + r"\b"
            added.append(Vocabulary(phrase, f'"{phrase}"', pattern, pattern))
    scope = next((term for term in known if term.label == "데이터센터"), None)
    alternatives = [term for term in known if term != scope]
    if len(alternatives) > 1 and any(term.label == "공급망" for term in alternatives):
        alternatives = [term for term in alternatives if term.label != "공급망"]
    return [
        (term, scope if term != scope else None)
        for term in (added + alternatives or known)[:_MAX_TERMS]
    ]


def _sentences(html: str):
    soup = BeautifulSoup(re.sub(r"^\s*<\?xml[^>]+>", "", html), "lxml")
    for tag in soup.find_all(["script", "style", "ix:hidden", "ix:header"]):
        tag.decompose()
    containers = {"p", "div", "li", "td", "th", "section", "h1", "h2", "h3", "h4"}
    # Group adjacent inline elements, including XBRL spans, while preserving block
    # boundaries. An issuer name in another cell or paragraph can't become a party.
    block = None
    parts = []
    for node in soup.find_all(string=True):
        if not node.strip() or isinstance(node, Comment):
            continue
        parent = node.find_parent(containers)
        if parent is not block and parts:
            yield from _split_sentences(parts)
            parts = []
        block = parent
        parts.append(str(node))
    if parts:
        yield from _split_sentences(parts)


def _split_sentences(parts):
    text = " ".join(" ".join(parts).split())
    # Preserve punctuation attached to inline markup. Omit fragmentary matches.
    text = re.sub(r" +([.,;!?])", r"\1", text)
    yield from (
        sentence
        for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])", text)
        if 30 <= len(sentence) <= 660 and sentence.endswith((".", "!", "?"))
    )


def _claim(sentence: str, pattern: str) -> tuple[str, str | None]:
    clause = re.split(r",\s+and\s+we\b|;", sentence, maxsplit=1, flags=re.IGNORECASE)[0]
    if not _NEGATED_OR_UNCERTAIN.search(clause):
        for label, expression in _TRADE_PATTERNS:
            match = expression.search(clause)
            if match and re.search(pattern, match["goods"], re.IGNORECASE):
                return label, match["party"]
        if (match := _ANONYMOUS_CUSTOMER.search(clause)) and re.search(
            pattern, match[0], re.IGNORECASE
        ):
            return "고객 관계 명시 · 고객사 익명", None
    if _RISK.search(sentence):
        if _NEGATED.search(sentence):
            return "의존·조달 문맥 · 관계 미확인", None
        return (
            "수요·공급능력 위험 언급"
            if _DEMAND.search(sentence)
            else "의존·조달 위험 언급"
        ), None
    if _DEMAND.search(sentence):
        return "수요·시장 동향 언급", None
    if _NEGATED_OR_UNCERTAIN.search(clause):
        return "언급 · 거래 미확인", None
    if _ISSUER_SUPPLY.search(clause) and re.search(pattern, clause, re.IGNORECASE):
        return "발행사 공급 사업 언급", None
    if re.search(r"\b(?:we|our)\b", sentence, re.IGNORECASE):
        return "발행사 사업·제품 언급", None
    return "언급 · 거래 미확인", None


def _excerpt(html: str, term: Vocabulary, context: Vocabulary | None):
    ranked = []
    for sentence in _sentences(html):
        if not re.search(term.pattern, sentence, re.IGNORECASE):
            continue
        if context and not re.search(context.pattern, sentence, re.IGNORECASE):
            continue
        label, party = _claim(sentence, term.pattern)
        tier = {
            "고객 관계 명시 · 고객사 익명": 5,
            "수요·공급능력 위험 언급": 4,
            "의존·조달 위험 언급": 4,
            "발행사 공급 사업 언급": 4,
            "수요·시장 동향 언급": 3,
            "발행사 사업·제품 언급": 2,
        }.get(label, 1)
        ranked.append(
            (
                6 if party else tier,
                bool(_AI.search(sentence)),
                -len(sentence),
                sentence,
                label,
                party,
            )
        )
    if not ranked:
        return None
    _, explicit_ai, _, sentence, label, party = max(ranked, key=lambda item: item[:3])
    return {
        "excerpt": sentence,
        "evidenceClass": label,
        "party": party,
        "explicitAi": explicit_ai,
    }


def _filing(hit, cutoff, forms):
    try:
        source = hit["_source"]
        accession, _, document = hit["_id"].partition(":")
        ciks = source["ciks"]
        filed = date.fromisoformat(source["file_date"])
        ticker = source["display_names"][0].split("  (CIK")[0][:110]
        if (
            source.get("sequence") != 1
            or source.get("form") not in forms
            or accession != source.get("adsh")
            or not re.fullmatch(r"\d{10}-\d{2}-\d{6}", accession)
            or not re.fullmatch(r"[\w.-]+\.html?", document, re.IGNORECASE)
            or len(ciks) != 1
            or not re.fullmatch(r"[0-9]{1,10}", ciks[0])
            or not cutoff - timedelta(days=365) <= filed <= cutoff
            or not ticker
        ):
            return None
        cik = int(ciks[0])
        raw_period = source.get("period_ending") or ""
        period = date.fromisoformat(raw_period) if _DAY.fullmatch(raw_period) else None
        url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{accession.replace('-', '')}/{document}"
        return {
            "issuerId": f"cik:{cik:010}",
            "ticker": ticker,
            "form": source["form"],
            "filingDate": filed.isoformat(),
            "reportDate": period.isoformat() if period and period <= filed else None,
            "filingId": accession,
            "sourceUrl": url,
            "evidenceUrl": url,
        }
    except (AttributeError, KeyError, IndexError, TypeError, ValueError):
        return None


def _search(term, context, cutoff, forms):
    # EFTS applies AND between adjacent quoted phrases, but its endpoint did
    # not return hits for grouped OR clauses. Synonyms still match in the document.
    query = (
        f"{context.search.split(' OR ')[0]} {term.search.split(' OR ')[0]}"
        if context
        else term.search
    )
    try:
        response = json.loads(
            read_source(
                _SEARCH,
                sec=True,
                max_bytes=2_000_000,
                params={
                    "q": query,
                    "forms": ",".join(forms),
                    "dateRange": "custom",
                    "startdt": (cutoff - timedelta(days=365)).isoformat(),
                    "enddt": cutoff.isoformat(),
                },
            )
        )
        hits = response["hits"]["hits"]
        if not isinstance(hits, list):
            return [], "search_unavailable"
    except (ResearchCanvasDataError, AttributeError, ValueError, KeyError, TypeError):
        return [], "search_unavailable"
    found = {}
    unavailable = False
    for hit in hits[:_MAX_DOCUMENTS_PER_QUERY]:
        if not (filing := _filing(hit, cutoff, forms)) or filing["issuerId"] in found:
            continue
        try:
            html = read_source(filing["sourceUrl"], sec=True, max_bytes=8_000_000)
        except ResearchCanvasDataError:
            unavailable = True
            continue
        details = _excerpt(html, term, context)
        if details:
            found[filing["issuerId"]] = {
                **filing,
                **details,
                "aiContextRequested": bool(context),
                "topic": term.label,
                "topicId": f"product:{term.pattern.casefold()}",
            }
        if len(found) >= _MAX_ROWS_PER_TERM:
            break
    return list(found.values()), "partial_documents" if unavailable else "searched"


def _graph(rows):
    by_product = defaultdict(set)
    edges = set()
    for row in rows:
        issuer, filing, term = (
            row["issuerId"],
            f"filing:{row['filingId']}",
            row["topicId"],
        )
        digest = sha256(f"{filing}\n{row['excerpt']}".encode()).hexdigest()[:20]
        sentence = f"sentence:{digest}"
        by_product[term].add(issuer)
        edges.update(
            (
                (issuer, "filed", filing),
                (filing, "contains", sentence),
                (sentence, "mentions", term),
            )
        )
        if row["party"]:
            party_id = f"named_party:{row['party']}"
            edges.update(
                (
                    (sentence, "names_party", party_id),
                    (issuer, row["evidenceClass"], party_id),
                )
            )
    for row in rows:
        row["sharedMention"] = len(by_product[row["topicId"]]) > 1
    return [list(edge) for edge in sorted(edges)]


async def filing_alternative(question: str) -> dict:
    """Return directly citable passages and paths. No DB, vectors or model calls."""
    dates = _DAY.findall(question)
    try:
        cutoff = (
            min(date.today(), date.fromisoformat(dates[-1])) if dates else date.today()
        )
    except ValueError:
        return {
            "rows": [],
            "scopeNote": "요청 기준일을 확인하지 못했습니다.",
            "mode": "edgar_request_graph",
        }
    forms = list(dict.fromkeys(_FORM.findall(question.upper()))) or [
        "10-K",
        "10-Q",
        "20-F",
    ]
    topics = _query_terms(question)
    if not topics:
        return {
            "rows": [],
            "scopeNote": "요청별 EDGAR 어휘 그래프에서 검색어를 식별하지 못했습니다. 검색할 제품 또는 기술의 영문 표현을 따옴표로 지정할 수 있습니다.",
            "mode": "edgar_request_graph",
        }

    async def lookup(term, context):
        try:
            async with asyncio.timeout(30):
                return await asyncio.to_thread(_search, term, context, cutoff, forms)
        except TimeoutError:
            return [], "timed_out"

    groups = await asyncio.gather(*(lookup(*topic) for topic in topics))
    rows = [row for group, _ in groups for row in group]
    start = cutoff - timedelta(days=365)
    notes = [
        f"요청별 EDGAR 어휘 그래프 · {start}~{cutoff} 제출 · {', '.join(forms)} · 검색어별 상위 {_MAX_DOCUMENTS_PER_QUERY}개 결과 내 확인된 본문 표본입니다."
    ]
    for (term, context), (group, status) in zip(topics, groups, strict=True):
        label = (f"{context.label} " if context else "") + term.label
        findings = " / ".join(
            f"{row['ticker']} ({row['evidenceClass']}"
            + (f" · {row['party']}" if row["party"] else "")
            + (
                " · AI 표현 확인"
                if row["explicitAi"]
                else " · AI 문맥 미확인"
                if context
                else ""
            )
            + ")"
            for row in group
        )
        result = {
            "search_unavailable": "EDGAR 검색에 연결하지 못했습니다.",
            "timed_out": "제한 시간 내 원문 검증을 마치지 못했습니다.",
            "partial_documents": "일부 공시 원문을 열지 못했습니다.",
        }.get(status, "")
        notes.append(
            f"{label} · {findings or '해당 표본에서 확인한 문장 없음'}. {result}".rstrip()
        )
    if rows:
        if not any(row["party"] for row in rows):
            notes.append("확인 문장 안의 명시된 거래 당사자는 미확인입니다.")
        notes.append(
            "공통 제품 언급은 여러 발행사의 별도 공시에 같은 용어가 나온 경우입니다. 거래·의존 여부는 발췌별로 표시합니다."
        )
        if any(context for _, context in topics):
            notes.append(
                "AI 문맥은 해당 문장에 AI 관련 표현이 있을 때만 표시하며 AI 계약 여부는 별도로 확인해야 합니다."
            )
    return {
        "rows": rows,
        "edges": _graph(rows),
        "scopeNote": "\n\n".join(notes),
        "mode": "edgar_request_graph",
        "forms": forms,
        "asOf": cutoff.isoformat(),
        "startDate": start.isoformat(),
    }
