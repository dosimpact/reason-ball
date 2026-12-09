"""Server-owned Research Canvas skills and per-turn activation."""

from functools import lru_cache
from pathlib import Path
from typing import Annotated, TypedDict

from deepagents.backends import FilesystemBackend
from deepagents.middleware.skills import SkillMetadata, SkillsMiddleware, SkillsState
from langchain_core.messages import HumanMessage
from langgraph.runtime import Runtime
from pydantic import Field, StringConstraints, TypeAdapter

SkillId = Annotated[str, StringConstraints(pattern=r"^[a-z0-9-]{1,64}$")]
SkillIds = Annotated[list[SkillId], Field(max_length=3)]
skill_ids_adapter = TypeAdapter(SkillIds)


class SkillSummary(TypedDict):
    id: str
    label: str
    description: str


_middleware = SkillsMiddleware(
    backend=FilesystemBackend(root_dir=Path(__file__).parent),
    sources=["/skills/"],
    system_prompt=None,
)


@lru_cache(maxsize=1)
def _metadata() -> list[SkillMetadata]:
    state = _middleware.before_agent({}, Runtime(), {})
    if not state or state.get("skills_load_errors") or not state.get("skills_metadata"):
        raise RuntimeError("Research Canvas skill catalog could not be loaded")
    return state["skills_metadata"]


def list_skills() -> list[SkillSummary]:
    return [
        {"id": skill["name"], "label": skill["metadata"].get("label", skill["name"]), "description": skill["description"]}
        for skill in sorted(_metadata(), key=lambda item: item["name"])
    ]


def validate_skill_ids(ids: list[str]) -> None:
    if not ids:
        return
    available = {skill["name"] for skill in _metadata()}
    if len(set(ids)) != len(ids) or not available.issuperset(ids):
        raise ValueError("사용 가능한 리서치 스킬을 중복 없이 선택해 주세요.")


def prepare_pinned_skills(ids: list[str] | None) -> SkillsState:
    """Prepare the combined explicit and automatically selected skill IDs."""
    if not ids:
        return {}
    validate_skill_ids(ids)
    return {"skills_metadata": _metadata(), "pinned_skills": ids}


async def pin_prepared_skills(state: SkillsState) -> list[HumanMessage]:
    ids = state.get("pinned_skills") or []
    if not ids:
        return []
    update = await _middleware.abefore_model(state, Runtime())
    messages = (update or {}).get("messages", [])
    if len(messages) != len(ids):
        raise ValueError("선택한 리서치 스킬을 불러오지 못했습니다.")
    return messages
