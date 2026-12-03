"""Load file-based prompts for graph modules."""

from pathlib import Path


def read_prompt(path: Path) -> str:
    """Read UTF-8 prompt text, removing only the file's final newline."""
    return path.read_text(encoding="utf-8").removesuffix("\n")
