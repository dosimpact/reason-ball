"""Filing-aware synthesis context around an already ranked, verbatim excerpt."""

import re

MAX_SYNTHESIS_PASSAGES = 8
MAX_CONTEXT_CHARACTERS = 2400
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+|\n+")


def filing_context(text: str, excerpt: str) -> str:
    """Expand within one filing chunk while preserving its ranked excerpt."""
    if len(text) <= MAX_CONTEXT_CHARACTERS:
        return text.strip()
    offset = text.find(excerpt) if excerpt else 0
    if offset < 0:
        return excerpt[:MAX_CONTEXT_CHARACTERS].strip()
    excerpt_end = offset + len(excerpt)
    first = max(
        0, min(offset - MAX_CONTEXT_CHARACTERS // 4, len(text) - MAX_CONTEXT_CHARACTERS)
    )
    stop = first + MAX_CONTEXT_CHARACTERS
    boundaries = [match.end() for match in _SENTENCE_END.finditer(text)]
    start = next((point for point in boundaries if first <= point <= offset), first)
    end = next(
        (point for point in reversed(boundaries) if excerpt_end <= point <= stop), stop
    )
    return text[start:end].strip()


def synthesis_rows(rows, *, use_filing_context=False):
    evidence = []
    for row in rows[:MAX_SYNTHESIS_PASSAGES]:
        item = {
            key: row[key]
            for key in ("ticker", "form", "filingDate", "itemCode", "paths")
        }
        item["excerpt"] = row["excerpt"][:420]
        if use_filing_context:
            item["filingId"] = row["filingId"]
            item["excerpt"] = row.get("filingContext", row["excerpt"])
        evidence.append(item)
    return evidence


def filing_synthesis_rows(rows, items):
    expanded = [
        {**row, "filingContext": filing_context(item["text"], row["excerpt"])}
        for row, item in zip(
            rows[:MAX_SYNTHESIS_PASSAGES], items[:MAX_SYNTHESIS_PASSAGES], strict=True
        )
    ]
    return synthesis_rows(expanded, use_filing_context=True)
