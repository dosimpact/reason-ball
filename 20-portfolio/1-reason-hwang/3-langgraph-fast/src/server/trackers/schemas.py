"""Pydantic request/response schemas for tracker read APIs."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ProjectSummary(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: str
    label: str
    ticker: str
    underlying: str | None = None
    mode: Literal["gold-legacy", "generic"] | str
    description: str | None = None


class ProjectsResponse(BaseModel):
    snapshotId: str
    publishedAt: str | None = None
    defaultProject: str
    projects: list[ProjectSummary] = Field(default_factory=list)


class GenericEnvelope(BaseModel):
    model_config = ConfigDict(extra="allow")

    snapshotId: str
    project: str | None = None
    status: str | None = None
    data: dict[str, Any] | None = None
