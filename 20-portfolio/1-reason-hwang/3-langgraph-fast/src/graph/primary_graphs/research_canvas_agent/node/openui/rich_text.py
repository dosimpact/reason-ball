"""Research Canvas bindings for editable narrative."""

import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from graph.subgraph.openui_output.workflow import GeneratedUI

from .program import NAME, literal, tokens

_MARKDOWN_LINK = re.compile(r"!?(?:\[([^\]\n]+)\])\((https?://[^\s()]+(?:\([^()\s]*\)[^\s()]*)*)\)")
_EDITOR_BINDING = re.compile(rf"\bRichTextEditor\s*\(\s*(\${NAME})(?=\s*[,\)])")


class _Node(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Bold(_Node):
    type: Literal["bold"]


class TextRun(_Node):
    type: Literal["text"]
    text: Annotated[str, Field(min_length=1)]
    marks: list[Bold] | None = None


class HeadingLevel(_Node):
    level: Literal[3]


class Heading(_Node):
    type: Literal["heading"]
    attrs: HeadingLevel
    content: list[TextRun] | None = None


class Paragraph(_Node):
    type: Literal["paragraph"]
    content: list[TextRun] | None = None


class RichTextDocument(_Node):
    type: Literal["doc"]
    content: list[Heading | Paragraph] | None = None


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
        "".join(run.text for run in (block.content or []))
        for document in documents
        for block in (document.content or [])
    )[:limit]


def rich_text_document(text: str) -> dict:
    """Translate supported prose formatting and preserve citation labels and URLs as text."""
    blocks = []
    for chunk in re.split(r"\n\s*\n", text.strip()):
        for line in chunk.splitlines():
            if not line.strip():
                continue
            heading = re.match(r"^#{1,6}\s+(.+)", line)
            node = {"type": "heading", "attrs": {"level": 3}} if heading else {"type": "paragraph"}
            body = heading[1] if heading else re.sub(r"^\s*[-*+]\s+", "• ", line)
            body = _MARKDOWN_LINK.sub(r"\1 (\2)", body)
            node["content"] = [
                {"type": "text", "text": part, **({"marks": [{"type": "bold"}]} if index % 2 else {})}
                for index, part in enumerate(re.split(r"\*\*([^*\n]+)\*\*", body))
                if part
            ]
            blocks.append(node)
    return {"type": "doc", "content": blocks or [{"type": "paragraph"}]}


def rich_text_block(name: str, title: str, text: str) -> tuple[str, str]:
    document = rich_text_document(text)
    content = document["content"]
    heading = {"type": "heading", "attrs": {"level": 3}, "content": [{"type": "text", "text": title}]}
    first_line = "".join(run["text"] for run in content[0].get("content", []))
    if " ".join(first_line.split()).casefold() == " ".join(title.split()).casefold():
        content[0] = heading
    else:
        content.insert(0, heading)
    binding = f"${name}_document"
    return (
        f"{binding} = {literal(document)}",
        f"RichTextEditor({binding},{literal(title)})",
    )
