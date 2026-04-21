from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class WorkItemSource(str, Enum):
    LINEAR = "linear"
    GITHUB = "github"
    TRELLO = "trello"
    JIRA = "jira"
    UNKNOWN = "unknown"


class WorkItem(BaseModel):
    source: WorkItemSource = WorkItemSource.UNKNOWN
    external_id: str = ""
    title: str = ""
    state: str | None = None
    url: str | None = None
    assignee: str | None = None
    updated_at: str | None = None
    raw: dict[str, Any] = Field(default_factory=dict)
