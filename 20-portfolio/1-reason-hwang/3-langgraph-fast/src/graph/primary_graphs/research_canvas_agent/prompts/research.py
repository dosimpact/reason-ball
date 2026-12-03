"""Load system prompts for Research Canvas research."""

from pathlib import Path

from graph.shared.prompt_loader import read_prompt

_PROMPT = read_prompt(Path(__file__).with_name("research.md"))
_CANVAS_PROMPT = read_prompt(Path(__file__).with_name("connected-canvas.md"))
_TODO_PROMPT = read_prompt(Path(__file__).with_name("research-todos.md"))
