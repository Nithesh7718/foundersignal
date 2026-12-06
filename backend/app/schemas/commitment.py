import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

VALID_COMMITMENT_STATUSES = {
    "inferred",
    "confirmed",
    "rejected",
    "in_progress",
    "completed",
}

VALID_SIGNAL_CATEGORIES = {
    "commitment",
    "decision",
    "blocker",
    "progress",
    "action_item",
}

VALID_CERTAINTIES = {
    "confirmed_fact",
    "inferred",
    "unknown",
}

VALID_COMMITMENT_TRANSITIONS: dict[str, set[str]] = {
    "inferred": {"confirmed", "rejected"},
    "confirmed": {"in_progress", "completed", "rejected"},
    "rejected": {"inferred"},  # rejected commitments can only be reopened to inferred
    "in_progress": {"completed"},
    "completed": set(),  # terminal state: no further transitions allowed
}


class CommitmentCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)
    description: str | None = None
    source_quote: str = Field(..., min_length=1)
    status: str = Field("inferred", max_length=50)
    confidence_score: float | None = Field(None, ge=0.0, le=1.0)
    signal_category: str = Field("commitment", max_length=50)
    certainty: str = Field("inferred", max_length=50)
    extracted_deadline_text: str | None = Field(None, max_length=120)
    speaker: str | None = None
    timestamp_start: float | None = None
    timestamp_end: float | None = None
    assignee_id: uuid.UUID | None = None
    project_id: uuid.UUID | None = None
    due_date: datetime | None = None
    evidence_hash: str | None = None


class CommitmentUpdate(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=255)
    description: str | None = None
    status: str | None = Field(None, max_length=50)
    signal_category: str | None = Field(None, max_length=50)
    assignee_id: uuid.UUID | None = None
    project_id: uuid.UUID | None = None
    due_date: datetime | None = None


class BulkCommitmentReviewRequest(BaseModel):
    commitment_ids: list[uuid.UUID] = Field(..., min_length=1, max_length=100)
    status: Literal["confirmed", "rejected", "inferred"]
    project_id: uuid.UUID | None = None
    assignee_id: uuid.UUID | None = None


class CommitmentHealthSummary(BaseModel):
    overdue_count: int = 0
    stale_count: int = 0
    pending_review_count: int = 0
    blocker_count: int = 0
    total_open_count: int = 0


class CommitmentResponse(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    conversation_id: uuid.UUID
    project_id: uuid.UUID | None = None
    title: str
    description: str | None = None
    status: str
    confidence_score: float | None = Field(None, ge=0.0, le=1.0)
    signal_category: str = "commitment"
    certainty: str = "inferred"
    extracted_deadline_text: str | None = None
    source_quote: str
    speaker: str | None = None
    timestamp_start: float | None = None
    timestamp_end: float | None = None
    evidence_hash: str | None = None
    reviewed_by_id: uuid.UUID | None = None
    reviewed_at: datetime | None = None
    assignee_id: uuid.UUID | None = None
    due_date: datetime | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
