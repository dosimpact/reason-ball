"""Translate explicit selected-block commands into draft operations."""

import re
from dataclasses import dataclass
from typing import Literal, TypedDict
from unicodedata import normalize


class MoveOneStep(TypedDict):
    kind: Literal["move"]
    blockId: str
    direction: Literal["up", "down"]


class MoveToBlock(TypedDict):
    kind: Literal["move"]
    blockId: str
    targetId: str
    position: Literal["before", "after", "inside"]


class DeleteBlocks(TypedDict):
    kind: Literal["delete"]
    blockIds: list[str]


CanvasOperation = MoveOneStep | MoveToBlock | DeleteBlocks


@dataclass(frozen=True)
class LayoutRequest:
    operation: CanvasOperation | None = None
    answer: str = ""


_KOREAN_SOURCE = r"(?:(?:선택(?:한|된)?\s*|고른\s*|이\s*|해당\s*)블록(?:들)?(?:을|를)?\s*)?"
_ENGLISH_SOURCE = r"(?:(?:the\s+)?(?:selected\s+|this\s+)?blocks?\s+)?"
_MOVE = r"(?:옮겨|이동해|이동시켜)\s*(?:줘|주세요|주십시오)"
_STEP = r"(?:(?:한|1)\s*(?:칸|단계)\s*)?"
_DELETE_KO = re.compile(_KOREAN_SOURCE + r"(?:삭제해|지워|제거해)\s*(?:줘|주세요|주십시오)")
_DELETE_EN = re.compile(r"(?:please\s+)?(?:delete|remove)(?:\s+(?:the\s+)?(?:selected\s+|this\s+)?blocks?)?", re.IGNORECASE)
_RELATIVE_KO = re.compile(_KOREAN_SOURCE + _STEP + r"(?P<where>위|아래)(?:로)?\s*" + _MOVE)
_VERB_STEP_KO = re.compile(_KOREAN_SOURCE + _STEP + r"(?P<where>올려|내려)\s*(?:줘|주세요|주십시오)")
_RELATIVE_EN = re.compile(r"(?:please\s+)?move\s+" + _ENGLISH_SOURCE + r"(?:one\s+(?:slot|position|step)\s+)?(?P<where>up|down)", re.IGNORECASE)
_NAMED_KO = re.compile(_KOREAN_SOURCE + r"(?P<title>.+?)\s*(?P<where>앞(?:으로|에)|뒤(?:로|에)|안(?:으로|에))\s*" + _MOVE)
_NAMED_EN = re.compile(r"(?:please\s+)?move\s+" + _ENGLISH_SOURCE + r"(?P<where>before|after|inside|into)\s+(?P<title>.+)", re.IGNORECASE)
_POSITIONS: dict[str, Literal["before", "after", "inside"]] = {
    "앞으로": "before", "앞에": "before", "before": "before",
    "뒤로": "after", "뒤에": "after", "after": "after",
    "안으로": "inside", "안에": "inside", "inside": "inside", "into": "inside",
}


def _title_key(title: str) -> str:
    return " ".join(normalize("NFC", title).split()).casefold()


def _destination(title: str, blocks: list[dict]) -> list[str]:
    title = title.strip()
    quotes = {'"': '"', "'": "'", "‘": "’", "“": "”", "「": "」"}
    labels = [title]
    if title.endswith(" 블록"):
        labels.append(title.removesuffix(" 블록").rstrip())
    keys = {
        _title_key(label[1:-1] if label[:1] in quotes and label.endswith(quotes[label[0]]) else label)
        for label in labels
    }
    return [block["id"] for block in blocks if _title_key(block["title"]) in keys]


def requested_canvas_operation(
    question: str, selected_ids: list[str], blocks: list[dict],
) -> LayoutRequest | None:
    command = normalize("NFC", question.strip()).rstrip(".!。！").strip()
    if any(mark in command for mark in ("?", "？", "\n", "\r")):
        return None
    if _DELETE_KO.fullmatch(command) or _DELETE_EN.fullmatch(command):
        if not selected_ids:
            return LayoutRequest(answer="삭제할 블록을 선택해 주세요.")
        return LayoutRequest(operation={"kind": "delete", "blockIds": selected_ids})

    relative = (
        _RELATIVE_KO.fullmatch(command) or _VERB_STEP_KO.fullmatch(command)
        or _RELATIVE_EN.fullmatch(command)
    )
    named = (
        _NAMED_KO.fullmatch(command) or _NAMED_EN.fullmatch(command)
        if relative is None else None
    )
    if relative is None and named is None:
        return None
    if len(selected_ids) != 1:
        return LayoutRequest(answer="옮길 블록을 하나만 선택해 주세요.")
    source = selected_ids[0]
    if relative is not None:
        direction = "up" if relative["where"].casefold() in ("위", "올려", "up") else "down"
        return LayoutRequest(operation={"kind": "move", "blockId": source, "direction": direction})

    assert named is not None
    targets = _destination(named["title"], blocks)
    if len(targets) != 1:
        return LayoutRequest(answer="이동할 위치의 블록 제목을 하나로 확인할 수 없습니다. 정확한 제목을 알려 주세요.")
    return LayoutRequest(operation={
        "kind": "move", "blockId": source, "targetId": targets[0],
        "position": _POSITIONS[named["where"].casefold()],
    })
