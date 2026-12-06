import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.commitment import CommitmentHealthSummary


class BriefingCommitmentItem(BaseModel):
    id: uuid.UUID
    conversation_id: uuid.UUID
    conversation_title: str
    title: str
    status: str
    signal_category: str = "commitment"
    extracted_deadline_text: str | None = None
    due_date: datetime | None = None
    speaker: str | None = None
    source_quote: str


class RecurringCommitmentThread(BaseModel):
    topic_key: str
    conversation_count: int
    items: list[BriefingCommitmentItem] = Field(default_factory=list)


class BriefingResponse(BaseModel):
    workspace_id: uuid.UUID
    generated_at: datetime
    health: CommitmentHealthSummary
    pending_review: list[BriefingCommitmentItem] = Field(default_factory=list)
    overdue: list[BriefingCommitmentItem] = Field(default_factory=list)
    blockers: list[BriefingCommitmentItem] = Field(default_factory=list)
    recurring_threads: list[RecurringCommitmentThread] = Field(default_factory=list)
    briefing_text: str
