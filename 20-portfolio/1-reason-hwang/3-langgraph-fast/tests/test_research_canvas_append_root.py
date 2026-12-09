import pytest

from graph.primary_graphs.research_canvas_agent.node.openui.program import (
    append_children,
    new_canvas_item_errors,
    statements,
)


@pytest.mark.parametrize(
    ("root", "expected"),
    [
        ('Row([first], 8, "start", "between", true)', 'Row([first,new], 8, "start", "between", true)'),
        ('Card([first], "outline")', 'Card([first,new], "outline")'),
        ('Disclosure("Reference [x,y]", [first])', 'Disclosure("Reference [x,y]", [first,new])'),
        ('CanvasItem("root", "Panel", [])', 'CanvasItem("root", "Panel", [new])'),
        ('QueryPanel(items, @Run(data), [first,])', 'QueryPanel(items, @Run(data), [first,new])'),
    ],
)
def test_append_preserves_arguments_outside_the_existing_child_slot(root, expected):
    assert append_children(statements(f"root = {root}"), ["new"]) == f"root = {expected}"


def test_append_refuses_a_root_without_a_child_array():
    with pytest.raises(ValueError, match="루트에 블록을 추가"):
        append_children(statements('root = Text("reference [x]")'), ["new"])


def test_new_content_rejects_canvas_item_calls_but_allows_quoted_text():
    assert new_canvas_item_errors('added = CanvasItem ("new", "메모", [])')
    assert new_canvas_item_errors('added = Markdown("CanvasItem(...) 사용 예제")') == []
