"""Assemble the always-on Markdown instructions for every Research Canvas runtime."""

from pathlib import Path

from graph.shared.prompt_loader import read_prompt

_PROMPT_DIR = Path(__file__).parent


def load_research_prompt(directory: Path) -> str:
    """Load the main file and top-level defaults in filename order."""
    defaults = sorted(
        path for path in (directory / "defaults").iterdir()
        if path.suffix == ".md" and path.is_file()
    )
    return "\n\n".join(read_prompt(path) for path in [directory / "research.md", *defaults])


_PROMPT = load_research_prompt(_PROMPT_DIR)
_CANVAS_PROMPT = read_prompt(_PROMPT_DIR / "connected-canvas.md")
_TODO_PROMPT = read_prompt(_PROMPT_DIR / "research-todos.md")
