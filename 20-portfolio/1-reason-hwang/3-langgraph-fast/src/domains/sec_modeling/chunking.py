"""Ordered Item blocks, repeated table context, and sentence-boundary overlap."""

import re

import tiktoken
from bs4 import BeautifulSoup
from bs4.element import NavigableString, Tag

BLOCKS = {
    "div",
    "p",
    "li",
    "section",
    "article",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "table",
    "ul",
    "ol",
}


def _is_page_footer(block):
    if block.name not in {"div", "p"} or not re.fullmatch(
        r"[0-9]+", block.get_text().strip()
    ):
        return False
    following = block.next_sibling
    while isinstance(following, NavigableString) and not following.strip():
        following = following.next_sibling
    if not isinstance(following, Tag) or following.name != "hr":
        return False
    wrappers = [block, *block.find_all()]
    if any(tag.name not in {"div", "p", "span"} for tag in wrappers):
        return False
    if any(
        parent.name in {"table", "a"} or parent.name.startswith("ix:")
        for parent in block.parents
    ):
        return False
    return any(
        re.search(
            r"(?:^|;)\s*text-align\s*:\s*center\s*(?:;|$)",
            tag.get("style", ""),
            re.IGNORECASE,
        )
        for tag in wrappers
    )


def _blocks(node):
    pending = []
    for child in node.children:
        if isinstance(child, NavigableString):
            pending.append(str(child))
        elif isinstance(child, Tag):
            if child.name == "br":
                pending.append(" ")
                continue
            if child.name in BLOCKS or child.find(list(BLOCKS)):
                text = " ".join("".join(pending).split())
                if text:
                    yield "text", text
                pending = []
                if child.name == "table":
                    yield "table", child
                elif _is_page_footer(child):
                    yield "page-footer", child.get_text().strip()
                else:
                    yield from _blocks(child)
            else:
                pending.append(child.get_text("", strip=False))
    text = " ".join("".join(pending).split())
    if text:
        yield "text", text


def _bounded_fragments(text, maximum, encoding, *, prefix=""):
    """Split exactly at decodable token boundaries, keeping all source characters."""
    tokens = encoding.encode(text)
    available = maximum - len(encoding.encode(prefix))
    start = 0
    while start < len(tokens):
        stop = min(start + available, len(tokens))
        while stop > start:
            try:
                fragment = encoding.decode(tokens[start:stop], errors="strict")
            except UnicodeDecodeError:
                stop -= 1
                continue
            result = prefix + fragment
            if len(encoding.encode(result)) <= maximum:
                yield result
                break
            stop -= 1
        else:
            raise ValueError("Unable to split source text without losing characters")
        start = stop


def _prose(text, maximum, encoding):
    current = []
    for sentence in re.split(r'(?<=[.!?])\s+(?=[A-Z0-9“"(])', text):
        if not sentence.strip():
            continue
        if len(encoding.encode(sentence)) > maximum:
            if current:
                yield " ".join(current)
                current = []
            # A single long sentence has no sentence boundary; split losslessly at words.
            segment = []
            for word in sentence.split():
                if len(encoding.encode(word)) > maximum:
                    if segment:
                        yield " ".join(segment)
                        segment = []
                    yield from _bounded_fragments(word, maximum, encoding)
                    continue
                if len(encoding.encode(" ".join([*segment, word]))) > maximum:
                    yield " ".join(segment)
                    segment = []
                segment.append(word)
            current = [" ".join(segment)] if segment else []
            continue
        if len(encoding.encode(" ".join([*current, sentence]))) > maximum:
            yield " ".join(current)
            overlap = []
            for previous in reversed(current):
                if len(encoding.encode(" ".join([previous, *overlap]))) > 80:
                    break
                overlap.insert(0, previous)
            while (
                overlap
                and len(encoding.encode(" ".join([*overlap, sentence]))) > maximum
            ):
                overlap.pop(0)
            current = overlap
        current.append(sentence)
    if current:
        yield " ".join(current)


def _table(table, preceding, maximum, encoding):
    rows = [
        "\t".join(
            cell.get_text(" ", strip=True)
            for cell in row.find_all(["td", "th"], recursive=False)
        )
        for row in table.find_all("tr")
        if row.find_parent("table") is table
    ]
    if not rows:
        return
    # SEC tables often use td, not th; repeat the first two rows including year/unit.
    context = preceding if len(encoding.encode(preceding)) <= 120 else ""
    prefix = "\n".join(part for part in [context, *rows[:2]] if part)
    if len(encoding.encode(prefix)) > maximum:
        yield from _bounded_fragments(prefix, maximum, encoding)
        prefix = ""
    current = prefix
    for row in rows[2:]:
        contextual_row = "\n".join(part for part in (prefix, row) if part)
        if len(encoding.encode(contextual_row)) > maximum:
            if current and current != prefix:
                yield current
            repeated_header = prefix + "\n" if prefix else ""
            if len(encoding.encode(repeated_header)) > maximum // 2:
                # Keep the full header as its own chunk when it leaves little room for row text.
                if current == prefix and prefix:
                    yield prefix
                repeated_header = ""
            yield from _bounded_fragments(row, maximum, encoding, prefix=repeated_header)
            current = ""
            continue
        candidate = "\n".join(part for part in (current, row) if part)
        if len(encoding.encode(candidate)) > maximum:
            yield current
            current = contextual_row
        else:
            current = candidate if current else contextual_row
    if current.strip():
        yield current


MODEL2_CHUNKER_VERSION = "sec-chunker/8"


def is_context_dependent_negative(text):
    first_line = " ".join(text.strip().partition("\n")[0].split())
    return bool(re.fullmatch(
        r"(?:None|Not applicable)\.?(?: [0-9]{1,4}(?:\s*\|\s*[0-9]{4} 10-K)?)?",
        first_line,
        re.IGNORECASE,
    ))


def chunk_html(html, maximum=800):
    if maximum < 81:
        raise ValueError("Chunk limit must exceed maximum 80-token overlap")
    encoding = tiktoken.get_encoding("cl100k_base")
    chunks, prose, preceding = [], [], ""

    def flush_prose():
        if prose and not (len(prose) == 1 and prose[0][0] == "page-footer"):
            chunks.extend(
                _prose("\n".join(text for _, text in prose), maximum, encoding)
            )
        prose.clear()

    for kind, block in _blocks(BeautifulSoup(html, "html.parser")):
        if kind == "table":
            flush_prose()
            chunks.extend(_table(block, preceding, maximum, encoding))
        else:
            assert isinstance(block, str)
            combined = "\n".join([*(text for _, text in prose), block])
            if prose and len(encoding.encode(combined)) > maximum:
                flush_prose()
            prose.append((kind, block))
            preceding = block
    flush_prose()
    return chunks


def is_reserved_item(chunks):
    lines = [line.strip() for chunk in chunks for line in chunk.splitlines() if line.strip()]
    if len(lines) not in (1, 3):
        return False
    heading = re.fullmatch(
        r"Item\s+[0-9]+[A-Z]?\s*[.:]?\s*(?:\(\s*Reserved\s*\)|\[\s*Reserved\s*\])\.?",
        lines[0],
        re.IGNORECASE,
    )
    return bool(heading) and (
        len(lines) == 1
        or (
            bool(re.fullmatch(r"[0-9]{1,4}", lines[1]))
            and lines[2].casefold() == "table of contents"
        )
    )


def is_item_heading(chunk, item):
    title = " ".join((item.get("title") or "").split()).rstrip(".")
    text = " ".join(chunk.split()).rstrip(".")
    item_code = re.escape(item["itemCode"])
    return bool(title and re.fullmatch(
        rf"Item\s+{item_code}\s*[.:]?\s+{re.escape(title)}", text, re.IGNORECASE
    ))


def source_lines(chunk):
    return [" ".join(line.split()) for line in chunk.splitlines() if line.strip()]


def navigation_line(line):
    return bool(re.fullmatch(
        r"(?:Table of Contents|Part [IVX]+|[0-9]{1,4}(?:\s*\|\s*[0-9]{4} 10-K)?)",
        line,
        re.IGNORECASE,
    ))


def issuer_page_label(line, issuer):
    footer = re.fullmatch(r"(.+?) [0-9]{4} 10-K [0-9]{1,4}", line, re.IGNORECASE)
    if not footer or not issuer:
        return False

    def issuer_stem(name):
        return re.sub(
            r",?\s+(?:corp(?:oration)?|inc(?:orporated)?|ltd|limited)\.?$",
            "",
            " ".join(name.casefold().split()),
        )

    return issuer_stem(footer[1]) == issuer_stem(issuer)


def navigation_only(lines, issuer=""):
    return bool(lines) and all(
        navigation_line(line) or issuer_page_label(line, issuer) for line in lines
    ) and any(
        re.fullmatch(r"Table of Contents|Part [IVX]+", line, re.IGNORECASE)
        for line in lines
    )


def is_empty_summary_chunk(chunk, item, issuer=""):
    if item["itemCode"] != "16" or (item.get("title") or "").casefold().rstrip(".") != "form 10-k summary":
        return False
    lines = source_lines(chunk)
    if lines and is_item_heading(lines[0], item):
        lines = lines[1:]
    return bool(lines and re.fullmatch(
        r"(?:None|Not applicable)\.?(?: [0-9]{1,4}(?:\s*\|\s*[0-9]{4} 10-K)?)?",
        lines[0],
        re.IGNORECASE,
    ) and (
        len(lines) == 1 or navigation_only(lines[1:], issuer)
    ))


def item_search_chunks(item, issuer=""):
    chunks = chunk_html(item["displayHtml"])
    if is_reserved_item(chunks):
        return None
    eligible = []
    for index, chunk in enumerate(chunks):
        lines = source_lines(chunk)
        if index == 0 and lines and is_item_heading(lines[0], item) and (
            len(lines) == 1 or navigation_only(lines[1:], issuer)
        ):
            continue
        if is_empty_summary_chunk(chunk, item, issuer):
            continue
        if navigation_only(lines, issuer):
            continue
        eligible.append(chunk)
    return eligible if eligible or not chunks else None
