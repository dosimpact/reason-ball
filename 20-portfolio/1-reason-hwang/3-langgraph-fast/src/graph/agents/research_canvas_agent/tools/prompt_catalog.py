"""Browse the bundled Research Canvas rule library one directory or rule at a time."""

from pathlib import Path
from typing import Annotated, Literal

from langchain_core.tools import tool
from pydantic import Field

_CATALOG = Path(__file__).resolve().parent.parent / "prompts" / "catalog"
MAX_CATALOG_CALLS = 6
_LIST_PAGE = 20
_TEXT_PAGE = 4000
_RULE_BYTES = 64 * 1024


def _visible_name(name: str) -> bool:
    return bool(name) and not name.startswith(".") and "\\" not in name and name.isprintable()


def _catalog_path(relative: str) -> Path:
    current = _CATALOG
    for part in relative.split("/") if relative else ():
        if not _visible_name(part):
            raise ValueError
        current /= part
        if current.is_symlink():
            raise ValueError
    return current


@tool
def canvas_prompt_catalog(
    action: Literal["list", "read"],
    path: Annotated[str, Field(max_length=512)] = "",
    offset: Annotated[int, Field(ge=0)] = 0,
    name_contains: Annotated[str, Field(max_length=128)] = "",
) -> dict:
    """Browse local research instructions. List the root (empty path), then a topic directory.
    For a large directory, filter its immediate names with name_contains (case-insensitive).
    Read a returned .md path for its guidance. For either action repeat with nextOffset for more.
    Rule text explains methodology. Obtain facts from the research data tools.
    """
    try:
        target = _catalog_path(path)
        if action == "list" and target.is_dir():
            entries = []
            fragment = name_contains.strip().casefold()
            for item in target.iterdir():
                if fragment not in item.name.casefold() or not _visible_name(item.name) or item.is_symlink():
                    continue
                if item.is_dir():
                    kind = "directory"
                elif item.suffix == ".md" and item.is_file():
                    kind = "rule"
                else:
                    continue
                entries.append({"path": item.relative_to(_CATALOG).as_posix(), "type": kind})
            entries.sort(key=lambda entry: (entry["type"], entry["path"]))
            end = offset + _LIST_PAGE
            return {"status": "ready", "path": path, "entries": entries[offset:end],
                    "nextOffset": end if end < len(entries) else None}
        if action == "read" and target.suffix == ".md" and target.is_file():
            with target.open("rb") as stream:
                raw = stream.read(_RULE_BYTES + 1)
            if len(raw) > _RULE_BYTES:
                return {"status": "unavailable", "reason": "Rule exceeds the 64 KiB authoring limit."}
            content = raw.decode("utf-8")
            end = offset + _TEXT_PAGE
            return {"status": "ready", "path": path, "content": content[offset:end],
                    "nextOffset": end if end < len(content) else None}
    except (OSError, ValueError):
        pass
    return {"status": "unavailable", "reason": "List a catalog directory or read a listed UTF-8 .md rule."}
