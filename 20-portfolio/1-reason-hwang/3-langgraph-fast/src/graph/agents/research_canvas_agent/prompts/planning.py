"""Load the Research Canvas planning prompt."""

from pathlib import Path

from graph.shared.prompt_loader import read_prompt

PLAN_PROMPT = read_prompt(Path(__file__).with_name("planning.md"))
