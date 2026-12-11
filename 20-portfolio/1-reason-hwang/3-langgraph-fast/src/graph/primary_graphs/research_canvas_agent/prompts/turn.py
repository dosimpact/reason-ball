"""File-based system prompts for Research Canvas turn steps."""

from pathlib import Path

from graph.shared.prompt_loader import read_prompt

_DIR = Path(__file__).parent

SYNTHESIS_PROMPT = read_prompt(_DIR / "synthesis.md")
NARRATIVE_PROMPT = read_prompt(_DIR / "narrative.md")
EDIT_PROMPT = read_prompt(_DIR / "edit.md")
ANSWER_PROMPT = read_prompt(_DIR / "answer.md")
REPAIR_PROMPT = read_prompt(_DIR / "repair.md")
PANEL_EXPLANATION_PROMPT = read_prompt(_DIR / "panel-explanation.md")
SEC_PILOT_PROMPT = read_prompt(_DIR / "sec-pilot.md")
