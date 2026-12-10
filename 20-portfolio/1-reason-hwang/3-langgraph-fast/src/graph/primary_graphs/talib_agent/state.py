"""Native TA-Lib datasets and named result state."""

from typing_extensions import TypedDict


class AnalysisData(TypedDict, total=False):
    datasets: dict[str, dict]
    results: dict[str, dict]
    current_result_ids: list[str]
    result_requests: dict[str, dict]
    presentation: dict | None
    followUps: list[str]
    followUpsStatus: str
    analysis_error: str | None
