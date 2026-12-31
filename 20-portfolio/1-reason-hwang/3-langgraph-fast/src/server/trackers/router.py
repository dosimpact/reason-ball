"""Read-only FastAPI router for published macro tracker snapshots.

Never performs upstream network requests, analysis computation, or disk writes.
"""
from __future__ import annotations

from typing import Annotated, NoReturn

from fastapi import APIRouter, HTTPException, Query, Response
from fastapi.responses import PlainTextResponse

from application.trackers.queries import (
    TrackerStoreError,
    get_correlations,
    get_history_csv,
    get_model_comparison,
    get_project,
    get_regression,
    get_score_history,
    get_series,
    list_projects,
)
from server.trackers.schemas import ProjectsResponse

router = APIRouter(prefix="/trackers/v1", tags=["trackers"])
NO_STORE = {"Cache-Control": "private, no-store"}


def _raise_http(error: TrackerStoreError) -> NoReturn:
    raise HTTPException(status_code=error.status_code, detail=str(error), headers=NO_STORE) from error


@router.get("/projects", response_model=ProjectsResponse)
def projects(response: Response):
    response.headers.update(NO_STORE)
    try:
        return list_projects()
    except TrackerStoreError as error:
        _raise_http(error)


@router.get("/projects/{project_id}")
def project_detail(
    project_id: str,
    response: Response,
    snapshotId: Annotated[str, Query(min_length=1, max_length=80)],
):
    response.headers.update(NO_STORE)
    try:
        return get_project(project_id, snapshotId)
    except TrackerStoreError as error:
        _raise_http(error)


@router.get("/projects/{project_id}/series")
def project_series(
    project_id: str,
    response: Response,
    snapshotId: Annotated[str, Query(min_length=1, max_length=80)],
    key: Annotated[str | None, Query(max_length=64)] = None,
):
    response.headers.update(NO_STORE)
    try:
        return get_series(project_id, snapshotId, key=key)
    except TrackerStoreError as error:
        _raise_http(error)


@router.get("/projects/{project_id}/history", response_class=PlainTextResponse)
def project_history(
    project_id: str,
    snapshotId: Annotated[str, Query(min_length=1, max_length=80)],
):
    try:
        csv_text = get_history_csv(project_id, snapshotId)
    except TrackerStoreError as error:
        _raise_http(error)
    return PlainTextResponse(content=csv_text, media_type="text/csv; charset=utf-8", headers=NO_STORE)


@router.get("/projects/{project_id}/score-history")
def project_score_history(
    project_id: str,
    response: Response,
    snapshotId: Annotated[str, Query(min_length=1, max_length=80)],
):
    response.headers.update(NO_STORE)
    try:
        return get_score_history(project_id, snapshotId)
    except TrackerStoreError as error:
        _raise_http(error)


@router.get("/projects/{project_id}/correlations")
def project_correlations(
    project_id: str,
    response: Response,
    snapshotId: Annotated[str, Query(min_length=1, max_length=80)],
    pair: Annotated[str | None, Query(max_length=128)] = None,
):
    response.headers.update(NO_STORE)
    try:
        return get_correlations(project_id, snapshotId, pair=pair)
    except TrackerStoreError as error:
        _raise_http(error)


@router.get("/projects/{project_id}/regression")
def project_regression(
    project_id: str,
    response: Response,
    snapshotId: Annotated[str, Query(min_length=1, max_length=80)],
    years: Annotated[int | None, Query()] = None,
    lag: Annotated[int | None, Query()] = None,
    model: Annotated[str | None, Query(max_length=32)] = None,
):
    response.headers.update(NO_STORE)
    try:
        return get_regression(project_id, snapshotId, years=years, lag=lag, model=model)
    except TrackerStoreError as error:
        _raise_http(error)


@router.get("/projects/{project_id}/model-comparison")
def project_model_comparison(
    project_id: str,
    response: Response,
    snapshotId: Annotated[str, Query(min_length=1, max_length=80)],
):
    response.headers.update(NO_STORE)
    try:
        return get_model_comparison(project_id, snapshotId)
    except TrackerStoreError as error:
        _raise_http(error)
