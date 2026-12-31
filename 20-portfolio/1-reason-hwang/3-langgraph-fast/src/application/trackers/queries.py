"""Thin read-only query facade isolating server.trackers from domains.trackers."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from domains.trackers.snapshot import (
    TrackerNotFoundError,
    TrackerStoreError,
    TrackerUnavailableError,
    TrackerValidationError,
    read_correlations,
    read_history_csv,
    read_model_comparison,
    read_project,
    read_projects,
    read_regression,
    read_score_history,
    read_series,
)

__all__ = [
    "TrackerNotFoundError",
    "TrackerStoreError",
    "TrackerUnavailableError",
    "TrackerValidationError",
    "get_correlations",
    "get_history_csv",
    "get_model_comparison",
    "get_project",
    "get_regression",
    "get_score_history",
    "get_series",
    "list_projects",
]


def list_projects(data_dir: Path | str | None = None) -> dict[str, Any]:
    return read_projects(override=data_dir)


def get_project(project_id: str, snapshot_id: str, data_dir: Path | str | None = None) -> dict[str, Any]:
    return read_project(project_id, snapshot_id, override=data_dir)


def get_series(
    project_id: str,
    snapshot_id: str,
    key: str | None = None,
    data_dir: Path | str | None = None,
) -> dict[str, Any]:
    return read_series(project_id, snapshot_id, key=key, override=data_dir)


def get_history_csv(project_id: str, snapshot_id: str, data_dir: Path | str | None = None) -> str:
    return read_history_csv(project_id, snapshot_id, override=data_dir)


def get_score_history(project_id: str, snapshot_id: str, data_dir: Path | str | None = None) -> dict[str, Any]:
    return read_score_history(project_id, snapshot_id, override=data_dir)


def get_correlations(
    project_id: str,
    snapshot_id: str,
    pair: str | None = None,
    data_dir: Path | str | None = None,
) -> dict[str, Any]:
    return read_correlations(project_id, snapshot_id, pair=pair, override=data_dir)


def get_regression(
    project_id: str,
    snapshot_id: str,
    years: int | None = None,
    lag: int | None = None,
    model: str | None = None,
    data_dir: Path | str | None = None,
) -> dict[str, Any]:
    return read_regression(project_id, snapshot_id, years=years, lag=lag, model=model, override=data_dir)


def get_model_comparison(project_id: str, snapshot_id: str, data_dir: Path | str | None = None) -> dict[str, Any]:
    return read_model_comparison(project_id, snapshot_id, override=data_dir)
