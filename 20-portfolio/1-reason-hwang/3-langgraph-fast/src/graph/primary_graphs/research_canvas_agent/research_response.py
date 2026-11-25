"""Present the evidence collected during a turn, including requests on existing canvases."""

from datetime import UTC, datetime
import json
import re

from typing import Annotated

from pydantic import AfterValidator, Field

Scalar = (
    Annotated[str, Field(max_length=4000)]
    | int
    | Annotated[float, Field(allow_inf_nan=False)]
    | bool
    | None
)
Record = Annotated[
    dict[Annotated[str, Field(max_length=80)], Scalar], Field(max_length=16)
]
History = Annotated[list[Record], Field(max_length=100)]
StateValue = Scalar | History


def _limit_records(state):
    size = sum(
        len(json.dumps(row, ensure_ascii=False, separators=(",", ":")).encode())
        for records in state.values()
        if isinstance(records, list)
        for row in records
    )
    if size > 12000:
        raise ValueError("저장 기록이 요청 크기 제한을 초과했습니다.")
    return state


ChatState = Annotated[dict[str, StateValue], AfterValidator(_limit_records)]


def research_lead(brief: str) -> str:
    """Copy complete findings from the researcher rather than introducing new claims."""
    brief = re.sub(r"```[^\n]*\n[\s\S]*?(?:```|\Z)", "", brief)
    lines = []
    for paragraph in brief.strip().split("\n\n"):
        text = "\n".join(
            line
            for line in paragraph.splitlines()
            if line.strip() and not line.lstrip().startswith(("#", "|"))
        )
        if not text:
            continue
        if len(text) > 650:
            sentences = re.split(r"(?<=[.!?。])\s+", text)
            text = sentences[0]
        if len(text) > 750 or (lines and len(" ".join(lines)) + len(text) > 650):
            break
        lines.append(text)
        if len(" ".join(lines)) >= 280:
            break
    return "\n\n".join(lines)


def fresh_observations_requested(question: str) -> bool:
    return bool(
        re.search(r"다시\s*조회|재조회|새로\s*고침|\brefresh\b", question, re.I)
    ) and not bool(
        re.search(
            r"(?:조회|고침)\s*(?:하지\s*마|없이)|without\s+refresh", question, re.I
        )
    )


def source_refresh_summary(program: str, observations: dict) -> str:
    """Compare per-source publication dates with dates explicitly recorded in the prior program."""
    dates = {}
    coverage = []
    for item in observations.values():
        payload = item.get("payload", {})
        dates.update(payload.get("sourceDates", {}))
        first = payload.get("firstDate")
        latest = payload.get("asOf")
        count = payload.get("observations")
        fetched = payload.get("fetchedAt")
        if payload.get("status") != "ready" or not all((first, latest, count, fetched)):
            continue
        source = payload.get("source") or "원자료"
        link = payload.get("sourceUrl")
        label = f"[{source}]({link})" if link else source
        lines = [
            f"{label} · 서버 조회 {fetched}",
            f"첫 관측일 {first} · 마지막 완료 관측일 {latest} · 유효 관측 {count:,}개",
        ]
        if "unavailableYears" in payload:
            excluded = [*payload["unavailableYears"], *payload.get("insufficientYears", [])]
            lines.append("제외한 연도: " + (", ".join(map(str, excluded)) or "없음"))
        if "missingDates" in payload:
            missing = payload["missingDates"]
            labels = ", ".join(missing[:10])
            if len(missing) > 10:
                labels += f" 외 {len(missing) - 10}일"
            lines.append("원자료가 표시한 결측일: " + (labels or "없음"))
        coverage.append("\n".join(lines))
    if not dates:
        return "\n\n".join(coverage)
    previous = dict(re.findall(r"([A-Z][A-Z0-9_-]{1,49})=(\d{4}-\d{2}-\d{2})", program))
    changed = [
        f"{key} {previous[key]} → {day}"
        for key, day in dates.items()
        if key in previous and day != previous[key]
    ]
    missing = [key for key in dates if key not in previous]
    today = datetime.now(UTC).date().isoformat()
    text = [
        f"{today} UTC 재조회. 원자료 최신 관측일은 "
        + ", ".join(f"{key} {day}" for key, day in dates.items())
        + "."
    ]
    if changed:
        text.append("관측일이 변경된 지표: " + ", ".join(changed) + ".")
    elif len(missing) < len(dates):
        text.append("이전 관측일을 확인한 지표에는 변경이 없습니다.")
    if missing:
        text.append(
            "이전 화면에 개별 최신 관측일이 없어 변경 여부를 판정할 수 없는 지표: "
            + ", ".join(missing)
            + "."
        )
    return "\n\n".join([" ".join(text), *coverage])
