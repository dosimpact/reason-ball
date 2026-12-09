import json

import pytest
from pydantic import ValidationError

from graph.primary_graphs.research_canvas_agent.node.openui.rich_text import (
    RichTextDocument,
    rich_text_block,
    rich_text_document,
    rich_text_excerpt,
)


def test_generated_markdown_preserves_title_levels_inline_marks_and_native_table():
    filing = "https://www.sec.gov/Archives/edgar/data/1045810/nvda.htm"
    markdown = (
        "# 실적 요약\n\n"
        "## 최근 공시\n\n"
        f"**매출**과 *비교 기준*의 [SEC 원문]({filing})입니다.\n\n"
        "| 회계연도 | 매출 (USD) |\n| --- | ---: |\n| 2026 | **100** |"
    )
    native = rich_text_document(markdown)
    document = RichTextDocument.model_validate(native)

    title, section, prose, table = native["content"]
    assert title["attrs"] == {"level": 1}
    assert section["attrs"] == {"level": 2}
    assert {"type": "text", "text": "매출", "marks": [{"type": "bold"}]} in prose["content"]
    assert {"type": "text", "text": "비교 기준", "marks": [{"type": "italic"}]} in prose["content"]
    assert {
        "type": "text", "text": "SEC 원문", "marks": [{"type": "link", "attrs": {"href": filing}}],
    } in prose["content"]
    assert table["type"] == "table"
    assert [cell["type"] for cell in table["content"][0]["content"]] == ["tableHeader", "tableHeader"]
    assert table["content"][1]["content"][1] == {
        "type": "tableCell",
        "content": [{"type": "paragraph", "content": [{"type": "text", "text": "100", "marks": [{"type": "bold"}]}]}],
    }
    parts = {"panel": 'panel = RichTextEditor($memo,"실적 요약")'}
    excerpt = rich_text_excerpt(parts, {"$memo": document})
    assert "회계연도 | 매출 (USD)\n2026 | 100" in excerpt
    assert "###" not in excerpt


def test_table_first_narrative_keeps_the_table_when_adding_a_label():
    binding, editor = rich_text_block(
        "financials", "최근 실적", "| 구분 | 수치 |\n|---|---|\n| 매출 | 15 |",
    )
    native = json.loads(binding.partition(" = ")[2])

    assert [block["type"] for block in native["content"]] == ["heading", "table"]
    assert native["content"][0]["content"][0]["text"] == "최근 실적"
    assert editor == 'RichTextEditor($financials_document,"최근 실적")'
    RichTextDocument.model_validate(native)


def test_rich_text_marks_allow_canonical_evidence_links_and_reject_unsafe_urls():
    evidence = (
        "/api/fastapi-langgraph/research-canvas/data/sec-pilot-evidence"
        "?generationId=demo&evidenceId=sec-pilot%3Ademo%3Aitem"
    )
    document = rich_text_document(f"[공시 발췌]({evidence})와 [외부 문서](//outside.example/a)")
    runs = document["content"][0]["content"]
    assert runs[0]["marks"] == [{"type": "link", "attrs": {"href": evidence}}]
    assert runs[-1] == {"type": "text", "text": "와 외부 문서"}

    runs[0]["marks"][0]["attrs"]["href"] = "javascript:alert(1)"
    with pytest.raises(ValidationError, match="지원하는 문서 링크"):
        RichTextDocument.model_validate(document)
