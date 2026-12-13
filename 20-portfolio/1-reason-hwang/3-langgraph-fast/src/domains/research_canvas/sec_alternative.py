"""Build a bounded vocabulary graph from public SEC documents for a single request."""

import asyncio
import sqlite3
from .lexical_store import LexicalStore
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
_AI_CANDIDATES = 6
_EXHIBIT_CANDIDATES = 5
_EXHIBIT = re.compile(r"EX-99(?:\.\d{1,2})?")
_CROSS_ISSUER = re.compile(
    r"협업|공동\s*개발|실명|거래|공급망|\b(?:collaborat\w*|joint development|counterpart\w*|supply chain)\b",
    re.IGNORECASE,
)
_DAY = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_FORM = re.compile(r"(?<![A-Z0-9-])(?:10-K|10-Q|20-F|8-K)(?![A-Z0-9-])")
_AI = re.compile(r"\b(?:AI|artificial intelligence|machine learning)\b", re.IGNORECASE)
_AI_REQUEST = re.compile(r"인공지능|\bAI\b|artificial intelligence", re.IGNORECASE)
_AI_DATA_CENTER = re.compile(
    r"\b(?:AI(?:[ -](?:driven|enabled|focused|ready|optimized|powered))?|artificial intelligence)"
    r"(?:[ -](?:computing|infrastructure|high-density))?[ -]+data[ -]?cent(?:er|re)s?\b|"
    r"\bdata[ -]?cent(?:er|re)s?(?:\s+[\w-]+){0,4}\s+"
    r"(?:for|supporting|dedicated to)\s+(?:AI|artificial intelligence)\b",
    re.IGNORECASE,
)
_FACETS = {
    "전력": (
        '"power distribution"',
        r"\b(?:power (?:supply|distribution)|electrical distribution|HVDC|circuit breaker)",
    ),
    "냉각": (
        '"liquid cooling"',
        r"\b(?:liquid[ -]cooling|liquid[ -]cooled|immersion cooling)",
    ),
}
_NAMED_COLLABORATION = re.compile(
    r"\b(?:collaboration|joint development|development collaboration|co-development|partnership) "
    r"agreement between (?P<left>[A-Z][\w&. -]{2,59}?) and "
    r"(?P<right>[A-Z][\w&. -]{1,59}?)(?= to | for | in order to |[,;.]|$)"
)
_STAGE = re.compile(
    r"\b(?:letter of intent|prototype|intends? to|are developing|is developing|"
    r"targeting|evaluation by|has not yet generated revenue|have not yet generated revenue)\b",
    re.IGNORECASE,
)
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
    r"^We (?:manufacture|sell|supply|provide|deliver|offer|produce)\b|"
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
    comparison: str = ""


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
        r"\b(?:power|electricity|electrical distribution)\b",
        r"전력|배전|\b(?:power|electricity)\b",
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
        "메모리·패키징 수요와 공정 개발·고객 적용 여부",
    ),
    Vocabulary(
        "반도체 제조 장비",
        '"semiconductor manufacturing equipment" OR "wafer fabrication equipment"',
        r"\b(?:semiconductor manufacturing equipment|wafer fabrication equipment)\b",
        r"반도체.{0,10}장비|\b(?:semiconductor manufacturing equipment|wafer fabrication equipment)\b",
        "호환 장비 공급·도입 지연의 위험",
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


def _paragraphs(html: str):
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
            yield list(_split_sentences(parts))
            parts = []
        block = parent
        parts.append(str(node))
    if parts:
        yield list(_split_sentences(parts))


def _split_sentences(parts):
    text = " ".join(" ".join(parts).split())
    # Preserve punctuation attached to inline markup. Omit fragmentary matches.
    text = re.sub(r" +([.,;!?])", r"\1", text)
    start = 0
    for split in re.finditer(r"(?<=[.!?])\s+(?=[A-Z0-9])", text):
        left = text[max(start, split.start() - 12) : split.start()]
        right = text[split.end() : split.end() + 12]
        if re.search(r"\b(?:U\.S|U\.K|No|Fig|Mr|Ms|Dr)\.$", left) or (
            re.search(r"\b(?:Co|Pte|Pvt|Pty|Sdn)\.$", left, re.IGNORECASE)
            and re.match(r"(?:Ltd|Limited|GmbH|KG|Bhd)\b", right)
        ):
            continue
        yield text[start : split.start()]
        start = split.end()
    if text.endswith((".", "!", "?")):
        yield text[start:]


def _same_issuer(name: str, issuer: str) -> bool:
    label = issuer.split("  (", 1)[0].casefold()
    normalized = re.sub(r"[^\w]+", " ", name.casefold()).strip()
    return len(normalized) >= 4 and (
        label == normalized or label.startswith(normalized + " ")
    )


def _collaboration(sentence: str, pattern: str, issuer: str) -> str | None:
    if not issuer or _NEGATED_OR_UNCERTAIN.search(sentence):
        return None
    match = _NAMED_COLLABORATION.search(sentence)
    if not match or not re.search(pattern, sentence[match.end() :], re.IGNORECASE):
        return None
    for source, party in (
        (match["left"], match["right"]),
        (match["right"], match["left"]),
    ):
        if (
            _same_issuer(source, issuer)
            and not _same_issuer(party, issuer)
            and not re.search(
                r"\b(?:anonymous|unidentified|industry partner|a (?:customer|supplier|company)|and its)\b",
                party,
                re.IGNORECASE,
            )
        ):
            return party
    return None


def _claim(sentence: str, pattern: str, issuer: str = "") -> tuple[str, str | None]:
    clause = re.split(r",\s+and\s+we\b|;", sentence, maxsplit=1, flags=re.IGNORECASE)[0]
    if party := _collaboration(clause, pattern, issuer):
        return "개발 협업 명시", party
    if not _NEGATED_OR_UNCERTAIN.search(clause):
        for label, expression in _TRADE_PATTERNS:
            match = expression.search(clause)
            if match and re.search(pattern, match["goods"], re.IGNORECASE):
                return label, match["party"]
        if (match := _ANONYMOUS_CUSTOMER.search(clause)) and re.search(
            pattern, match[0], re.IGNORECASE
        ):
            return "고객 관계 명시 · 고객사 익명", None
    if re.search(
        r"\bour data cent(?:er|re)s?\b", sentence, re.IGNORECASE
    ) and re.search(
        r"\b(?:scarce|shortage|restrictions?|restrict|constraints?)\b",
        sentence,
        re.IGNORECASE,
    ):
        return "수요·공급능력 위험 언급", None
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
    if _STAGE.search(sentence):
        return "개발 계획·검증 단계", None
    if _NEGATED_OR_UNCERTAIN.search(clause):
        return "언급 · 거래 미확인", None
    if _ISSUER_SUPPLY.search(clause) and re.search(pattern, clause, re.IGNORECASE):
        return "발행사 공급 사업 언급", None
    if re.search(r"\b(?:we|our)\b", sentence, re.IGNORECASE):
        return "발행사 사업·제품 언급", None
    return "언급 · 거래 미확인", None


def _product_ai_use(sentence: str, product: str) -> bool:
    """Bind the product and data centre to an explicit use in the same clause."""
    normalized = re.sub(
        r'\(\s*[“"‘\x27]?AI[”"’\x27]?\s*\)', " AI ", sentence, flags=re.IGNORECASE
    )
    for clause in re.split(
        r"[;.!?]|\b(?:whereas|separately|but|while|unrelated|however)\b|"
        r",?\s+and\s+(?:our|their|we|it|the company)\b",
        normalized,
        flags=re.IGNORECASE,
    ):
        if _NEGATED.search(clause) or not re.search(product, clause, re.IGNORECASE):
            continue
        if _AI_DATA_CENTER.search(clause):
            return True
        # Restrict the intervening list to equipment terms, excluding unrelated
        # services or a second predicate that only happens to mention AI.
        for purpose in re.finditer(
            r"\b(?:for|supporting|dedicated to|designed to support)\s+"
            r"(?:the\s+)?(?:AI|artificial[ -]+intelligence)\b",
            clause,
            re.IGNORECASE,
        ):
            prefix = clause[: purpose.start()]
            dc = re.search(r"\bdata[ -]?cent(?:er|re)s?\b", prefix, re.IGNORECASE)
            item = re.search(product, prefix, re.IGNORECASE)
            if not dc or not item:
                continue
            tail = prefix[min(dc.start(), item.start()) :]
            if len(tail) <= 200 and re.fullmatch(
                r"(?:[\s,&/()-]|\b(?:data|centers?|centres?|datacenters?|infrastructure|"
                r"and|or|including|liquid|immersion|cooling|cooled|modular|thermal|"
                r"systems?|solutions?|power|supply|supplies|distribution|electrical|"
                r"equipment|components?|units?|hardware|products?|racks?|direct|"
                r"technolog(?:y|ies)|designed|optimized|intended|built|used)\b)+",
                tail,
                re.IGNORECASE,
            ):
                return True
    return False


def _excerpt(
    html: str,
    term: Vocabulary,
    context: Vocabulary | None,
    issuer="",
    ai_requested=False,
):
    ranked = []
    needs_ai = ai_requested and context is not None
    preferred = _FACETS.get(term.label, ("", ""))[1]
    for paragraph in _paragraphs(html):
        for index, sentence in enumerate(paragraph):
            if not 30 <= len(sentence) <= 660:
                continue
            if not re.search(term.pattern, sentence, re.IGNORECASE):
                continue
            direct_context = not context or re.search(
                context.pattern, sentence, re.IGNORECASE
            )
            ai_rank = 2 if needs_ai and _product_ai_use(sentence, term.pattern) else 0
            excerpt = sentence
            if needs_ai and not ai_rank:
                for neighbor in (index - 1, index + 1):
                    if not 0 <= neighbor < len(paragraph):
                        continue
                    nearby = paragraph[neighbor]
                    window = " ".join(
                        paragraph[min(index, neighbor) : max(index, neighbor) + 1]
                    )
                    if len(window) <= 900 and _AI_DATA_CENTER.search(nearby):
                        ai_rank, excerpt = 1, window
                        break
            if not direct_context and not ai_rank:
                continue
            label, party = _claim(sentence, term.pattern, issuer)
            tier = {
                "고객 관계 명시 · 고객사 익명": 5,
                "수요·공급능력 위험 언급": 4,
                "의존·조달 위험 언급": 4,
                "발행사 공급 사업 언급": 4,
                "개발 계획·검증 단계": 3,
                "수요·시장 동향 언급": 3,
                "발행사 사업·제품 언급": 2,
            }.get(label, 1)
            rank = (
                ai_rank,
                bool(preferred and re.search(preferred, sentence, re.IGNORECASE)),
                6 if party else tier,
            )
            ranked.append((rank, -len(excerpt), excerpt, label, party))
    if not ranked:
        return None
    rank, _, excerpt, label, party = max(ranked, key=lambda item: item[:2])
    ai_rank = rank[0]
    return {
        "excerpt": excerpt,
        "evidenceClass": label,
        "party": party,
        "explicitAi": bool(ai_rank) if needs_ai else bool(_AI.search(excerpt)),
        "aiEvidenceScope": "sentence"
        if ai_rank == 2
        else "paragraph"
        if ai_rank
        else None,
        "aiContextRequested": needs_ai,
        "_rank": rank,
    }


def _filing(hit, cutoff, forms):
    try:
        source = hit["_source"]
        accession, _, document = hit["_id"].partition(":")
        ciks = source["ciks"]
        filed = date.fromisoformat(source["file_date"])
        ticker = source["display_names"][0].split("  (CIK")[0][:110]
        form = source.get("form")
        exhibit = source.get("file_type", "") if form == "8-K" else ""
        if (
            (
                not _EXHIBIT.fullmatch(exhibit)
                if form == "8-K"
                else source.get("sequence") != 1
            )
            or form not in forms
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
            "form": form,
            "exhibit": exhibit or None,
            "filingDate": filed.isoformat(),
            "reportDate": period.isoformat() if period and period <= filed else None,
            "filingId": accession,
            "sourceUrl": url,
            "evidenceUrl": url,
        }
    except (AttributeError, KeyError, IndexError, TypeError, ValueError):
        return None


def _read_candidates(query, cutoff, forms):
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
        raise TypeError("EFTS result does not contain a hit list")
    return hits


def _search(term, context, cutoff, forms, ai_requested, include_exhibits):
    primary = [form for form in forms if form != "8-K"]
    query = (
        f"{context.search.split(' OR ')[0]} {term.search.split(' OR ')[0]}"
        if context
        else term.search
    )
    queries = [(query, primary, _MAX_DOCUMENTS_PER_QUERY)] if primary else []
    if primary and context and ai_requested and term.label in _FACETS:
        specific, _ = _FACETS[term.label]
        queries.insert(0, (f'"AI data center" {specific}', primary, _AI_CANDIDATES))
    if include_exhibits or "8-K" in forms:
        exhibit_query = (
            f'{term.search.split(" OR ")[0]} "collaboration"'
            if include_exhibits
            else query
        )
        queries.append((exhibit_query, ["8-K"], _EXHIBIT_CANDIDATES))

    found = {}
    scanned = set()
    search_failures = 0
    unavailable = False
    for text, candidate_forms, limit in queries:
        try:
            hits = _read_candidates(text, cutoff, candidate_forms)
        except (
            ResearchCanvasDataError,
            AttributeError,
            ValueError,
            KeyError,
            TypeError,
        ):
            search_failures += 1
            continue
        for hit in hits[:limit]:
            filing = _filing(hit, cutoff, candidate_forms)
            if not filing or filing["sourceUrl"] in scanned:
                continue
            scanned.add(filing["sourceUrl"])
            try:
                html = read_source(filing["sourceUrl"], sec=True, max_bytes=8_000_000)
            except ResearchCanvasDataError:
                unavailable = True
                continue
            details = _excerpt(html, term, context, filing["ticker"], ai_requested)
            if not details:
                continue
            rank = (details["_rank"], filing["filingDate"])
            issuer = filing["issuerId"]
            if issuer not in found or rank > found[issuer][0]:
                found[issuer] = (
                    rank,
                    {
                        **filing,
                        **details,
                        "topic": term.label,
                        "topicId": f"product:{term.pattern.casefold()}",
                    },
                )
    ranked = sorted(found.values(), key=lambda item: item[0], reverse=True)
    selected = [row for _, row in ranked[:_MAX_ROWS_PER_TERM]]
    if include_exhibits:
        # Preserve distinct confirmed relation types in the summary sample.
        leaders = {row["evidenceClass"]: row for _, row in reversed(ranked)}
        top = [
            leaders[k]
            for k in (
                "개발 협업 명시",
                "고객 관계 명시 · 고객사 익명",
                "의존·조달 위험 언급",
            )
            if k in leaders
        ]
        selected = (top + [row for row in selected if row not in top])[
            :_MAX_ROWS_PER_TERM
        ]
    for row in selected:
        row.pop("_rank", None)
    status = "searched"
    if queries and search_failures == len(queries):
        status = "search_unavailable"
    elif search_failures or unavailable:
        status = "partial_documents"
    return selected, status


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


def ai_evidence_label(row) -> str:
    if row.get("aiEvidenceScope") == "paragraph":
        return "같은 단락의 AI 데이터센터 문맥"
    if row.get("aiEvidenceScope") == "sentence":
        return "같은 문장의 AI 데이터센터 문맥"
    return (
        "AI 표현 확인"
        if row.get("explicitAi")
        else ("AI 데이터센터 문맥 미확인" if row.get("aiContextRequested") else "")
    )


def _findings(rows, topics, ai_requested):
    if not rows:
        return ""
    if ai_requested and any(context for _, context in topics):
        direct = []
        for term, context in topics:
            matches = [
                row
                for row in rows
                if row["topic"] == term.label and row.get("aiEvidenceScope")
            ]
            if context and matches:
                example = matches[0]
                direct.append(
                    f"{term.label} {len(matches)}건(대표 {example['ticker']} · {example['evidenceClass']})"
                )
        if direct:
            return (
                f"AI 데이터센터와 연결되는 공시 근거를 확인했습니다. {' / '.join(direct)}입니다. "
                "배전·액체냉각 관련 공시에는 개발·검증 단계와 운영 요구도 포함되며, 실제 공급 계약은 당사자와 거래 문구가 명시된 경우에만 확인할 수 있습니다."
            )
        return "공시에서 전력·냉각 관련 사업과 위험을 확인했지만, 이 표본에서는 AI 데이터센터와 연결되는 문장이나 단락을 찾지 못했습니다."

    contrasts = []
    for term, _ in topics:
        group = [row for row in rows if row["topic"] == term.label]
        named = next(
            (row for row in group if row["evidenceClass"] == "개발 협업 명시"), None
        )
        anonymous = next(
            (row for row in group if "고객사 익명" in row["evidenceClass"]), None
        )
        dependency = next(
            (row for row in group if row["evidenceClass"] == "의존·조달 위험 언급"),
            None,
        )
        evidence = []
        if named:
            evidence.append(f"{named['ticker']}와 {named['party']}의 개발 협업")
        if anonymous:
            evidence.append(f"{anonymous['ticker']}의 익명 고객 관계")
        if dependency:
            evidence.append(f"{dependency['ticker']}의 공시에 명시된 조달·공급 의존")
        if evidence:
            theme = f"{term.comparison} 판단의 근거로 " if term.comparison else ""
            contrasts.append(
                f"{term.label} 표본에서는 {theme}{', '.join(evidence)} 등을 확인했습니다."
            )
    if not contrasts:
        return ""
    return " ".join(contrasts[:2])


async def indexed_filings(question: str) -> dict:
    return await filing_alternative(question, store=LexicalStore())


async def filing_alternative(
    question: str, *, store=None, refresh=False, offline=False
) -> dict:
    """Use a daily topic index for approved vocabulary. Do not persist free text."""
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
    requested_forms = list(dict.fromkeys(_FORM.findall(question.upper())))
    forms = requested_forms or ["10-K", "10-Q", "20-F"]
    ai_requested = bool(_AI_REQUEST.search(question))
    include_exhibits = not requested_forms and bool(_CROSS_ISSUER.search(question))
    topics = _query_terms(question)
    if not topics:
        return {
            "rows": [],
            "scopeNote": "요청별 EDGAR 어휘 그래프에서 검색어를 식별하지 못했습니다. 검색할 제품 또는 기술의 영문 표현을 따옴표로 지정할 수 있습니다.",
            "mode": "edgar_request_graph",
        }

    async def fetch(term, context) -> tuple[list[dict], str]:
        try:
            async with asyncio.timeout(30):
                return await asyncio.to_thread(
                    _search,
                    term,
                    context,
                    cutoff,
                    forms,
                    ai_requested,
                    include_exhibits,
                )
        except TimeoutError:
            return [], "timed_out"

    async def lookup(term, context) -> tuple[list[dict], str, str, str]:
        if not store or term not in _VOCABULARY or dates or requested_forms:
            if offline:
                return [], "search_unavailable", "miss", ""
            group, status = await fetch(term, context)
            return group, status, "request", ""
        scope = store.key(term, context, forms, ai_requested, include_exhibits)
        try:
            saved = await asyncio.to_thread(store.read, scope, cutoff)
        except (sqlite3.Error, OSError, ValueError, KeyError):
            saved = None
        if saved and (offline or (not refresh and saved[1][0] == cutoff.isoformat())):
            group, meta = saved
            return (
                group,
                meta[2],
                "stored",
                f"{term.label} · 색인 기준 {meta[0]} · 수집 {meta[1]}"
                + (f" · 최근 갱신 실패 {meta[3]}" if meta[3] else ""),
            )
        if offline:
            return [], "search_unavailable", "miss", ""
        group, status = await fetch(term, context)
        try:
            updated = await asyncio.to_thread(
                store.update, scope, cutoff, group, status, _graph(group)
            )
        except (sqlite3.Error, OSError):
            updated = False
        if updated:
            return (
                group,
                status,
                "refreshed",
                f"{term.label} · EDGAR 수집 후 로컬 색인 저장",
            )
        if saved:
            return (
                saved[0],
                saved[1][2],
                "stale",
                f"{term.label} · 갱신 실패({status}), {saved[1][0]}까지의 이전 색인만 표시합니다. 최신 여부 미확인.",
            )
        return (
            group,
            status,
            "request",
            f"{term.label} · 저장 실패 또는 자료 부족, 요청별 원문 조회 범위",
        )

    results = await asyncio.gather(*(lookup(*topic) for topic in topics))
    groups = [(group, status) for group, status, _, _ in results]
    modes = {mode for _, _, mode, _ in results}
    indexed = modes <= {"stored", "stale", "refreshed"}
    label = "로컬 저장형 EDGAR 어휘 그래프" if indexed else "요청별 EDGAR 어휘 그래프"
    if not indexed and modes.intersection({"stored", "stale", "refreshed"}):
        label = "로컬 색인과 요청별 EDGAR 어휘 그래프 혼합"
    rows = [row for group, _ in groups for row in group]
    start = cutoff - timedelta(days=365)
    notes = [
        f"{label} · {start}~{cutoff} 제출 · {', '.join(forms)} · 주제별 기본 상위 {_MAX_DOCUMENTS_PER_QUERY}개 결과를 확인한 표본입니다."
    ]
    if ai_requested and any(context for _, context in topics):
        notes.append(
            f"AI 데이터센터와 배전·액체냉각을 함께 찾는 검색은 주제별 추가 {_AI_CANDIDATES}개 결과 이내로 제한했습니다."
        )
    if include_exhibits or "8-K" in forms:
        notes.append(
            f"8-K는 HTML 형식의 EX-99 부속서만 주제별 상위 {_EXHIBIT_CANDIDATES}개 결과에서 확인했습니다. 부속서의 기간 열은 연결된 8-K의 사건일입니다."
        )
    notes.extend(note for _, _, _, note in results if note)
    for (term, context), (group, status) in zip(topics, groups, strict=True):
        label = (f"{context.label} " if context else "") + term.label
        findings = " / ".join(
            f"{row['ticker']} ({row['evidenceClass']}"
            + (f" · {row['party']}" if row["party"] else "")
            + (f" · {ai_label}" if (ai_label := ai_evidence_label(row)) else "")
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
        if not any(
            row["party"]
            and row["evidenceClass"] in {"부품·장비 공급", "부품·장비 조달"}
            for row in rows
        ):
            notes.append(
                "확인 문장 안에서 공급·조달 거래의 실명 당사자는 미확인입니다."
            )
        notes.append(
            "공통 제품 언급은 여러 발행사의 별도 공시에 같은 용어가 나온 경우입니다. 거래·의존 여부는 발췌별로 표시합니다."
        )
        if ai_requested and any(context for _, context in topics):
            notes.append(
                "AI 데이터센터 표현은 동일 문장과 같은 단락의 인접 문장을 구분해 표시합니다."
            )
    return {
        "rows": rows,
        "edges": _graph(rows),
        "scopeNote": "\n\n".join(notes),
        "analysis": _findings(rows, topics, ai_requested),
        "mode": "edgar_local_graph" if indexed else "edgar_request_graph",
        "indexModes": sorted(modes),
        "forms": forms,
        "asOf": cutoff.isoformat(),
        "startDate": start.isoformat(),
    }
