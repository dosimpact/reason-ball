"""Research Canvas bindings for editable narrative."""

import re
from collections.abc import Iterator
from typing import Annotated, Literal
from urllib.parse import parse_qs, quote, urlsplit

from markdown_it import MarkdownIt
from markdown_it.token import Token
from pydantic import BaseModel, ConfigDict, Field, field_validator

from graph.subgraph.openui_output.workflow import GeneratedUI

from .program import NAME, literal, tokens

_MARKDOWN = MarkdownIt("commonmark", {"html": False}).enable("table")
_SEC_EVIDENCE_PATH = "/api/fastapi-langgraph/research-canvas/data/sec-pilot-evidence"
_EDITOR_BINDING = re.compile(rf"\bRichTextEditor\s*\(\s*(\${NAME})(?=\s*[,\)])")


class _Node(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Bold(_Node):
    type: Literal["bold"]


class Italic(_Node):
    type: Literal["italic"]


def _document_href(value: str) -> str | None:
    href = value.strip()
    try:
        parts = urlsplit(href)
    except ValueError:
        return None
    if parts.scheme in {"http", "https"} and parts.hostname:
        return href
    if parts.path != _SEC_EVIDENCE_PATH or parts.scheme or parts.netloc or parts.fragment:
        return None
    args = parse_qs(parts.query)
    generation = args.get("generationId", [""])[0]
    evidence = args.get("evidenceId", [""])[0]
    if not (
        re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", generation)
        and re.fullmatch(r"[A-Za-z0-9:._-]{1,1024}", evidence)
        and evidence.startswith(f"sec-pilot:{generation}:")
    ):
        return None
    canonical = f"{_SEC_EVIDENCE_PATH}?generationId={generation}&evidenceId={quote(evidence, safe='')}"
    return canonical if href == canonical else None


class LinkAttributes(_Node):
    href: str

    @field_validator("href")
    @classmethod
    def valid_document_href(cls, value: str) -> str:
        if (href := _document_href(value)) is None:
            raise ValueError("지원하는 문서 링크가 아닙니다.")
        return href


class Link(_Node):
    type: Literal["link"]
    attrs: LinkAttributes


class TextRun(_Node):
    type: Literal["text"]
    text: Annotated[str, Field(min_length=1)]
    marks: list[Annotated[Bold | Italic | Link, Field(discriminator="type")]] | None = None


class HeadingLevel(_Node):
    level: Literal[1, 2, 3]


class Heading(_Node):
    type: Literal["heading"]
    attrs: HeadingLevel
    content: list[TextRun] | None = None


class Paragraph(_Node):
    type: Literal["paragraph"]
    content: list[TextRun] | None = None


class TableCell(_Node):
    type: Literal["tableHeader", "tableCell"]
    content: Annotated[list[Paragraph], Field(min_length=1)]


class TableRow(_Node):
    type: Literal["tableRow"]
    content: Annotated[list[TableCell], Field(min_length=1)]


class Table(_Node):
    type: Literal["table"]
    content: Annotated[list[TableRow], Field(min_length=1)]


class RichTextDocument(_Node):
    type: Literal["doc"]
    content: list[Heading | Paragraph | Table] | None = None


class RichTextChange(_Node):
    binding: str
    document: RichTextDocument


class RichTextEdit(GeneratedUI):
    richTextChanges: list[RichTextChange] = Field(default_factory=list, max_length=8)


def editor_bindings(declaration: str) -> list[str]:
    return _EDITOR_BINDING.findall(tokens(declaration))


def editable_bindings(parts: dict[str, str], targets: set[str]) -> set[str]:
    """A runtime document update must affect exactly one existing editor."""
    return {
        binding
        for name in targets
        for binding in editor_bindings(parts[name])
        if binding in parts
        and _EDITOR_BINDING.match(tokens(parts[name]).partition("=")[2].lstrip())
        and sum(
            len(re.findall(rf"(?<![\w$]){re.escape(binding)}(?!\w)", tokens(line)))
            for line in parts.values()
        ) == 2
    }


def _block_excerpt(block: Heading | Paragraph | Table) -> str:
    if isinstance(block, Table):
        return "\n".join(
            " | ".join(" ".join(_block_excerpt(paragraph) for paragraph in cell.content) for cell in row.content)
            for row in block.content
        )
    return "".join(run.text for run in block.content or [])


def rich_text_excerpt(
    parts: dict[str, str], state: dict[str, RichTextDocument], limit: int = 4000,
) -> str | None:
    documents = [
        state[binding] for binding in dict.fromkeys(
            binding for line in parts.values() for binding in editor_bindings(line)
        ) if binding in state
    ]
    if not documents:
        return None
    return "\n\n".join(
        _block_excerpt(block)
        for document in documents
        for block in (document.content or [])
    )[:limit]


def _inline_runs(token: Token, prefix: str = "") -> list[dict]:
    runs = [{"type": "text", "text": prefix}] if prefix else []
    marks: list[dict | None] = []
    for child in token.children or []:
        match child.type:
            case "strong_open" | "em_open":
                marks.append({"type": "bold" if child.type == "strong_open" else "italic"})
                continue
            case "link_open":
                href = _document_href(child.attrGet("href") or "")
                marks.append({"type": "link", "attrs": {"href": href}} if href else None)
                continue
            case "strong_close" | "em_close" | "link_close":
                marks.pop()
                continue
            case "softbreak" | "hardbreak":
                text = " "
            case "text" | "code_inline" | "image":
                text = child.content
            case _:
                continue
        if not text:
            continue
        active = [mark for mark in marks if mark is not None]
        if runs and runs[-1].get("marks", []) == active:
            runs[-1]["text"] += text
        else:
            runs.append({"type": "text", "text": text, **({"marks": active} if active else {})})
    return runs


def _table_document(tokens: Iterator[Token]) -> dict:
    rows = []
    for token in tokens:
        match token.type:
            case "tr_open":
                cells = []
            case "th_open" | "td_open":
                cell_type = "tableHeader" if token.type == "th_open" else "tableCell"
            case "inline":
                paragraph = {"type": "paragraph", "content": _inline_runs(token)}
                cells.append({"type": cell_type, "content": [paragraph]})
            case "tr_close":
                rows.append({"type": "tableRow", "content": cells})
            case "table_close":
                break
    return {"type": "table", "content": rows}


def rich_text_document(text: str) -> dict:
    """Convert prose Markdown to the native document supported by RichTextEditor."""
    blocks = []
    numbering: list[int | None] = []
    heading = None
    prefix = ""
    tokens = iter(_MARKDOWN.parse(text))
    for token in tokens:
        match token.type:
            case "heading_open":
                heading = min(int(token.tag[1:]), 3)
            case "heading_close":
                heading = None
            case "bullet_list_open":
                numbering.append(None)
            case "ordered_list_open":
                numbering.append(int(token.attrGet("start") or 1))
            case "bullet_list_close" | "ordered_list_close":
                numbering.pop()
            case "list_item_open":
                number = numbering[-1]
                prefix = "• " if number is None else f"{number}. "
                if number is not None:
                    numbering[-1] = number + 1
            case "inline":
                block = {"type": "heading", "attrs": {"level": heading}} if heading else {"type": "paragraph"}
                block["content"] = _inline_runs(token, prefix)
                blocks.append(block)
                prefix = ""
            case "table_open":
                blocks.append(_table_document(tokens))
            case "fence" | "code_block":
                blocks.extend(
                    {"type": "paragraph", "content": [{"type": "text", "text": line}]}
                    for line in token.content.splitlines() if line
                )
    return {"type": "doc", "content": blocks or [{"type": "paragraph"}]}


def rich_text_block(name: str, title: str, text: str) -> tuple[str, str]:
    document = rich_text_document(text)
    content = document["content"]
    heading = {"type": "heading", "attrs": {"level": 3}, "content": [{"type": "text", "text": title}]}
    first_line = "".join(run.get("text", "") for run in content[0].get("content", []))
    if " ".join(first_line.split()).casefold() == " ".join(title.split()).casefold():
        content[0] = heading
    else:
        content.insert(0, heading)
    binding = f"${name}_document"
    return (
        f"{binding} = {literal(document)}",
        f"RichTextEditor({binding},{literal(title)})",
    )
