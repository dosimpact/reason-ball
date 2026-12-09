"""Deterministic bilingual passage and evidence-path ranking for the SEC pilot."""

import re
from collections import Counter
from functools import lru_cache

# A small filing vocabulary bridges common Korean intent to English source text.
# Each group counts once, regardless of variants or repeated mentions.
VOCABULARY = (
    (
        ("공급", "조달", "납품"),
        ("supply", "supplier", "suppliers", "supplies", "procurement", "sourcing"),
    ),
    (("구매", "매입"), ("buy", "purchase", "purchases", "purchased")),
    (
        ("의존", "의존도"),
        ("depend on", "dependency", "dependencies", "rely on", "reliance", "dependent"),
    ),
    (
        ("제조", "생산"),
        (
            "manufacturing",
            "manufacture",
            "manufactures",
            "production",
            "produce",
            "foundry",
        ),
    ),
    (("고객", "거래처"), ("customer", "customers", "client", "clients")),
    (
        ("라이선스", "사용권", "특허"),
        ("license", "licenses", "licensing", "patent", "patents"),
    ),
    (
        ("계약", "약정"),
        ("agreement", "agreements", "contract", "contracts", "commitment"),
    ),
    (("위험", "리스크"), ("risk", "risks", "exposure", "vulnerability")),
    (
        ("집중", "단일"),
        ("concentration", "concentrated", "single source", "sole source"),
    ),
    (("공급망",), ("supply chain", "sourcing")),
    (("수요",), ("demand", "orders", "order backlog")),
    (("시장",), ("market", "markets", "market share")),
    (("경쟁",), ("competition", "competitor", "competitors", "competitive")),
    (("비용", "원가"), ("cost", "costs", "expense", "expenses")),
    (
        ("투자", "설비"),
        ("investment", "investments", "capacity", "capital expenditures"),
    ),
    (("지역", "국가"), ("region", "regions", "geographic", "geographical", "country")),
    (
        ("수출", "규제"),
        ("export", "exports", "regulation", "regulatory", "trade restriction"),
    ),
    (
        ("제한", "제약", "부족"),
        ("restriction", "constraint", "constraints", "shortage", "shortages"),
    ),
    (("개발", "연구"), ("development", "research", "innovation")),
    (("사업",), ("business", "operations", "operating segment")),
    (("매출", "수익"), ("revenue", "revenues", "sales", "income")),
    (("제품",), ("product", "products")),
    (("기술",), ("technology", "technologies", "technical")),
    (("인수", "합병"), ("acquisition", "acquisitions", "merger", "mergers")),
    (("인력", "직원", "고용"), ("employee", "employees", "workforce", "employment")),
    (("제삼자", "외부"), ("third party", "third parties", "external")),
)
TOKEN = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*", re.ASCII)
SENTENCE = re.compile(r"(?<=[.!?])\s+|\n+")
BOUNDARIES = re.compile(r"[\W_]+")
STOP = frozenset(
    [
        "about",
        "across",
        "and",
        "are",
        "as",
        "at",
        "between",
        "both",
        "by",
        "can",
        "compare",
        "could",
        "did",
        "do",
        "does",
        "each",
        "find",
        "for",
        "from",
        "had",
        "has",
        "have",
        "how",
        "in",
        "into",
        "is",
        "it",
        "its",
        "me",
        "of",
        "on",
        "or",
        "our",
        "show",
        "so",
        "than",
        "that",
        "the",
        "their",
        "them",
        "then",
        "there",
        "these",
        "they",
        "this",
        "those",
        "through",
        "to",
        "two",
        "up",
        "us",
        "use",
        "used",
        "versus",
        "was",
        "we",
        "were",
        "what",
        "when",
        "where",
        "which",
        "who",
        "will",
        "with",
        "would",
        "year",
        "years",
        "your",
    ]
)
RELATION_TERMS = {
    "supplies": ("공급", "조달", "납품", "supplier", "supplies", "supply", "sourcing"),
    "buys_from": ("구매", "매입", "buy", "purchase", "procurement"),
    "depends_on": (
        "의존",
        "위험",
        "depend",
        "rely",
        "reliance",
        "dependent",
        "dependency",
    ),
    "makes": ("제조", "생산", "manufacturing", "manufacture", "produces", "production"),
    "uses": ("활용", "사용", "uses", "uses of", "utilizes"),
    "licenses_from": ("라이선스", "사용권", "license", "licenses", "licensing"),
}
TEMPORAL = (
    "과거",
    "이전",
    "이후",
    "변화",
    "변경",
    "기간",
    "연도",
    "전년",
    "최근",
    "신규",
    "changed",
    "changes",
    "previous",
    "prior",
    "historical",
    "earlier",
    "later",
    "since",
    "trend",
    "formerly",
    "recent",
    "subsequent",
)
DATED_EVIDENCE = re.compile(
    r"\b(?:19|20)[0-9]{2}\b|\b(?:previously|formerly|subsequently|year over year)\b",
    re.IGNORECASE,
)


def _fold(text):
    return BOUNDARIES.sub(" ", text.casefold()).strip()


@lru_cache(maxsize=512)
def _query_features(query):
    folded = _fold(query)
    padded = f" {folded} "
    groups = []
    covered = set()
    for korean, english in VOCABULARY:
        if any(word in query for word in korean) or any(
            f" {word} " in padded for word in english
        ):
            groups.append(english)
            covered.update(word for phrase in english for word in phrase.split())
    free_terms = [
        token
        for token in dict.fromkeys(TOKEN.findall(folded))
        if 2 <= len(token) <= 60 and token not in STOP and token not in covered
    ][:12]
    groups.extend((token,) for token in free_terms)
    folded_tokens = set(TOKEN.findall(folded))
    temporal = any(_has_marker(query, padded, mark) for mark in TEMPORAL)
    relations = {
        relation
        for relation, markers in RELATION_TERMS.items()
        if any(_has_marker(query, padded, mark) for mark in markers)
    }
    return tuple(groups[:16]), temporal, frozenset(relations), frozenset(folded_tokens)


def _has_marker(query, padded, marker):
    return marker in query if not marker.isascii() else f" {marker} " in padded


def query_terms(query):
    """Return bounded English terms for the v2 keyword candidate pool."""
    groups, _, _, _ = _query_features(query)
    # Take each group's first choice before adding alternates from larger groups.
    return list(
        dict.fromkeys(
            term
            for option in range(4)
            for group in groups
            if len(group) > option
            for term in (group[option],)
        )
    )[:48]


def _matches(text, groups):
    folded = f" {_fold(text)} "
    tokens = set(TOKEN.findall(folded))
    return {
        index
        for index, group in enumerate(groups)
        if any(
            term in tokens if " " not in term else f" {term} " in folded
            for term in group
        )
    }


def _rank_prior(rank):
    return 20 / (19 + rank) if rank else 0


def _issuer(candidate):
    return (
        candidate.get("issuer")
        or candidate.get("ticker")
        or candidate["filingId"].split(":")[1]
    )


def _verified_relation(candidate, groups, relations, mode):
    if not relations or mode == "A":
        return 0.0
    edges = candidate.get("ruleEdges", [])
    if mode == "C":
        edges = [*edges, *candidate.get("structuredEdges", [])]
    return 0.16 * max(
        (
            min(1.0, len(_matches(quote, groups)) / 2)
            for edge in edges
            if edge.get("relation") in relations
            and (quote := edge.get("quote"))
            and quote in candidate["text"]
        ),
        default=0.0,
    )


def _path_support(
    candidate, paths, evidence, lexical_matches, groups, query_tokens, temporal
):
    target_matches = lexical_matches[candidate["vectorId"]]
    if not target_matches:
        return 0.0
    best = 0.0
    for path in paths:
        if path.get("kind") != "shared_entity" or len(path.get("evidenceIds", ())) != 2:
            continue
        seed_id, target_id = path["evidenceIds"]
        seed = evidence.get(seed_id)
        if (
            not seed
            or target_id != candidate["vectorId"]
            or seed["filingId"] == candidate["filingId"]
        ):
            continue
        seed_matches = lexical_matches[seed_id]
        if not seed_matches:
            continue
        entity_words = set(
            TOKEN.findall(_fold(path.get("entity", "").partition(":")[2]))
        )
        shared = len(seed_matches & target_matches)
        entity_match = bool(entity_words and entity_words <= query_tokens)
        if not shared and not entity_match:
            continue
        score = 0.09 + 0.04 * min(shared, 3) + 0.05 * entity_match
        if (
            temporal
            and _issuer(candidate) == _issuer(seed)
            and candidate.get("reportDate")
            and seed.get("reportDate")
            and candidate["reportDate"] != seed["reportDate"]
            and all(DATED_EVIDENCE.search(item["text"]) for item in (seed, candidate))
        ):
            score += 0.08
        best = max(best, score)
    return best


def rerank(candidates, ranks, pathways, *, query, top_k, mode):
    """Score relevant evidence and cap the number of passages from one issuer."""
    groups, temporal, relations, query_tokens = _query_features(query)
    evidence = {item["vectorId"]: item for item in candidates.values()}
    matches = {
        identity: _matches(item["text"], groups) for identity, item in evidence.items()
    }
    scores = {}
    for key, item in candidates.items():
        item_ranks = ranks.get(key, {})
        coverage = len(matches[item["vectorId"]]) / max(len(groups), 1)
        local = max(
            (
                len(_matches(sentence, groups))
                for sentence in SENTENCE.split(item["text"])
            ),
            default=0,
        ) / max(len(groups), 1)
        score = (
            0.62 * _rank_prior(item_ranks.get("vector"))
            + 0.26 * _rank_prior(item_ranks.get("keyword"))
            + 0.38 * coverage
            + 0.2 * local
        )
        if mode != "A":
            path = _path_support(
                item,
                pathways.get(key, []),
                evidence,
                matches,
                groups,
                query_tokens,
                temporal,
            )
            if path:
                score += path + 0.05 * _rank_prior(item_ranks.get("graph"))
        score += _verified_relation(item, groups, relations, mode)
        scores[key] = score

    chosen = []
    by_issuer = Counter()
    filing_count = len({item["filingId"] for item in candidates.values()})
    issuer_limit = top_k if filing_count == 1 else max(1, (top_k + 2) // 3)
    for key in sorted(scores, key=lambda key: (-scores[key], key)):
        issuer = _issuer(candidates[key])
        if by_issuer[issuer] >= issuer_limit:
            continue
        by_issuer[issuer] += 1
        chosen.append((key, scores[key]))
        if len(chosen) == top_k:
            break
    return chosen
