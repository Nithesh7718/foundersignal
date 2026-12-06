import hashlib
import logging
import re
import time
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import (
    ConflictException,
    ForbiddenException,
    NotFoundException,
    ValidationException,
)
from app.models.commitment import Commitment
from app.models.transcript import Transcript
from app.models.user import User
from app.models.workspace import WorkspaceMembership
from app.providers.llm.base import LLMProvider, get_llm_provider
from app.schemas.commitment import (
    VALID_CERTAINTIES,
    VALID_COMMITMENT_STATUSES,
    VALID_COMMITMENT_TRANSITIONS,
    VALID_SIGNAL_CATEGORIES,
    BulkCommitmentReviewRequest,
    CommitmentCreate,
    CommitmentHealthSummary,
    CommitmentUpdate,
)
from app.services.conversation_service import ConversationService

logger = logging.getLogger(__name__)

STOP_WORDS = {
    "a",
    "an",
    "the",
    "and",
    "or",
    "but",
    "if",
    "then",
    "to",
    "for",
    "of",
    "at",
    "by",
    "from",
    "up",
    "about",
    "into",
    "over",
    "after",
    "is",
    "are",
    "was",
    "were",
    "be",
    "been",
    "being",
    "have",
    "has",
    "had",
    "do",
    "does",
    "did",
    "will",
    "would",
    "shall",
    "should",
    "may",
    "might",
    "must",
    "can",
    "could",
    "let",
    "lets",
    "our",
    "my",
    "your",
    "his",
    "her",
    "their",
    "we",
    "i",
    "you",
    "he",
    "she",
    "it",
    "they",
    "this",
    "that",
    "these",
    "those",
}


def normalize_action_tokens(text: str) -> str:
    """Normalize text into sorted significant tokens to prevent near-duplicate extractions."""
    cleaned = "".join(ch if ch.isalnum() or ch.isspace() else " " for ch in text.lower())
    tokens = [w for w in cleaned.split() if w not in STOP_WORDS and len(w) > 1]
    if not tokens:
        tokens = cleaned.split()
    return " ".join(sorted(tokens))


def compute_evidence_hash(conversation_id: uuid.UUID, source_quote: str, title: str) -> str:
    """Compute stable SHA-256 fingerprint from conversation, quote, and core action tokens."""
    norm_quote = " ".join(source_quote.strip().lower().split())
    norm_action = normalize_action_tokens(title)
    raw = f"{conversation_id}:{norm_quote}:{norm_action}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _resolve_segment_evidence(
    quote_text: str,
    segments: object,
) -> tuple[float | None, float | None, str | None]:
    """Match a verbatim source quote against STT segments to extract timestamps and speaker."""
    if not isinstance(segments, list) or not quote_text:
        return None, None, None

    norm_quote = " ".join(quote_text.lower().split())
    if not norm_quote:
        return None, None, None

    matched_starts: list[float] = []
    matched_ends: list[float] = []
    matched_speaker: str | None = None

    for seg in segments:
        if not isinstance(seg, dict):
            continue
        seg_text = str(seg.get("text") or "")
        norm_seg = " ".join(seg_text.lower().split())
        if not norm_seg:
            continue

        if norm_quote in norm_seg or (len(norm_seg) >= 12 and norm_seg in norm_quote):
            start = seg.get("start_time")
            end = seg.get("end_time")
            if isinstance(start, (int, float)):
                matched_starts.append(float(start))
            if isinstance(end, (int, float)):
                matched_ends.append(float(end))
            if matched_speaker is None and isinstance(seg.get("speaker"), str):
                sp = seg["speaker"].strip()
                if sp:
                    matched_speaker = sp

    if not matched_starts and not matched_ends:
        return None, None, None
    return (
        min(matched_starts) if matched_starts else None,
        max(matched_ends) if matched_ends else None,
        matched_speaker,
    )


_ISO_DATE_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?(?:Z|[+-]\d{2}:\d{2})?)?$"
)


def _parse_explicit_due_date(deadline_text: str | None) -> datetime | None:
    """Parse unambiguous ISO-8601 date/datetime strings; leave relative dates as None."""
    if not deadline_text:
        return None
    cleaned = deadline_text.strip()
    if not _ISO_DATE_RE.match(cleaned):
        return None
    try:
        parsed = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed


def _load_workspace_member_lookup(
    db: Session, workspace_id: uuid.UUID
) -> tuple[dict[str, uuid.UUID], dict[str, uuid.UUID]]:
    """Build exact full-name and unique first-name lookup maps for workspace members."""
    stmt = (
        select(User.id, User.full_name)
        .join(WorkspaceMembership, WorkspaceMembership.user_id == User.id)
        .where(WorkspaceMembership.workspace_id == workspace_id)
    )
    full_map: dict[str, uuid.UUID] = {}
    first_candidates: dict[str, list[uuid.UUID]] = {}
    for user_id, full_name in db.execute(stmt).all():
        norm_full = " ".join((full_name or "").lower().split())
        if not norm_full:
            continue
        full_map[norm_full] = user_id
        first = norm_full.split()[0]
        first_candidates.setdefault(first, []).append(user_id)

    unique_first_map = {k: v[0] for k, v in first_candidates.items() if len(v) == 1}
    return full_map, unique_first_map


class CommitmentService:
    """Business logic for extracted commitments, founder review, and status transitions."""

    @staticmethod
    def list_commitments(
        db: Session,
        workspace_id: uuid.UUID,
        conversation_id: uuid.UUID,
    ) -> Sequence[Commitment]:
        """List all commitments for a specific conversation."""
        # Verify conversation belongs to the workspace
        ConversationService.get_conversation(db, workspace_id, conversation_id)

        stmt = (
            select(Commitment)
            .where(
                Commitment.workspace_id == workspace_id,
                Commitment.conversation_id == conversation_id,
            )
            .order_by(Commitment.created_at.asc())
        )
        return db.execute(stmt).scalars().all()

    @staticmethod
    def list_workspace_commitments(
        db: Session,
        workspace_id: uuid.UUID,
        status: str | None = None,
        project_id: uuid.UUID | None = None,
        category: str | None = None,
        overdue_only: bool = False,
        limit: int = 100,
        offset: int = 0,
    ) -> Sequence[Commitment]:
        """List commitments across workspace with optional filters and pagination."""
        if status:
            if status not in VALID_COMMITMENT_STATUSES:
                allowed = ", ".join(sorted(VALID_COMMITMENT_STATUSES))
                raise ValidationException(f"Invalid status '{status}'. Allowed: {allowed}")
        if category:
            if category not in VALID_SIGNAL_CATEGORIES:
                allowed_cats = ", ".join(sorted(VALID_SIGNAL_CATEGORIES))
                raise ValidationException(f"Invalid category '{category}'. Allowed: {allowed_cats}")

        stmt = select(Commitment).where(Commitment.workspace_id == workspace_id)
        if status:
            stmt = stmt.where(Commitment.status == status)
        if project_id:
            stmt = stmt.where(Commitment.project_id == project_id)
        if category:
            stmt = stmt.where(Commitment.signal_category == category)
        if overdue_only:
            now = datetime.now(UTC)
            stmt = stmt.where(
                Commitment.due_date.is_not(None),
                Commitment.due_date < now,
                Commitment.status.in_(("confirmed", "in_progress")),
            )
        stmt = stmt.order_by(Commitment.created_at.desc()).offset(offset).limit(limit)
        return db.execute(stmt).scalars().all()

    @staticmethod
    def _validate_workspace_project(
        db: Session, workspace_id: uuid.UUID, project_id: uuid.UUID
    ) -> None:
        from app.models.project import Project

        proj = db.execute(
            select(Project.id).where(
                Project.id == project_id,
                Project.workspace_id == workspace_id,
            )
        ).scalar_one_or_none()
        if not proj:
            raise NotFoundException("Project not found in this workspace.")

    @staticmethod
    def _validate_workspace_assignee(
        db: Session, workspace_id: uuid.UUID, assignee_id: uuid.UUID
    ) -> None:
        member = db.execute(
            select(WorkspaceMembership.id).where(
                WorkspaceMembership.workspace_id == workspace_id,
                WorkspaceMembership.user_id == assignee_id,
            )
        ).scalar_one_or_none()
        if not member:
            raise ValidationException("Assignee is not a member of this workspace.")

    @staticmethod
    def get_commitment(
        db: Session,
        workspace_id: uuid.UUID,
        commitment_id: uuid.UUID,
    ) -> Commitment:
        """Fetch a single commitment enforcing workspace boundary."""
        stmt = select(Commitment).where(
            Commitment.id == commitment_id,
            Commitment.workspace_id == workspace_id,
        )
        commitment = db.execute(stmt).scalar_one_or_none()
        if not commitment:
            raise NotFoundException("Commitment not found in this workspace.")
        return commitment

    @staticmethod
    def create_commitment(
        db: Session,
        workspace_id: uuid.UUID,
        conversation_id: uuid.UUID,
        commitment_in: CommitmentCreate,
        role: str | None = None,
    ) -> Commitment:
        """Create a commitment attached to a conversation."""
        if role is not None and role not in ("owner", "admin", "member"):
            raise ForbiddenException(
                "You do not have permission to create commitments in this workspace."
            )

        ConversationService.get_conversation(db, workspace_id, conversation_id)

        if commitment_in.status not in VALID_COMMITMENT_STATUSES:
            allowed = ", ".join(sorted(VALID_COMMITMENT_STATUSES))
            raise ValidationException(
                f"Invalid status '{commitment_in.status}'. Allowed: {allowed}"
            )

        if commitment_in.signal_category not in VALID_SIGNAL_CATEGORIES:
            allowed_cats = ", ".join(sorted(VALID_SIGNAL_CATEGORIES))
            raise ValidationException(
                f"Invalid signal_category '{commitment_in.signal_category}'. "
                f"Allowed: {allowed_cats}"
            )

        if commitment_in.certainty not in VALID_CERTAINTIES:
            allowed_certs = ", ".join(sorted(VALID_CERTAINTIES))
            raise ValidationException(
                f"Invalid certainty '{commitment_in.certainty}'. Allowed: {allowed_certs}"
            )

        if commitment_in.project_id:
            CommitmentService._validate_workspace_project(
                db, workspace_id, commitment_in.project_id
            )
        if commitment_in.assignee_id:
            CommitmentService._validate_workspace_assignee(
                db, workspace_id, commitment_in.assignee_id
            )

        ev_hash = commitment_in.evidence_hash or compute_evidence_hash(
            conversation_id, commitment_in.source_quote, commitment_in.title
        )

        commitment = Commitment(
            workspace_id=workspace_id,
            conversation_id=conversation_id,
            project_id=commitment_in.project_id,
            title=commitment_in.title.strip(),
            description=commitment_in.description.strip() if commitment_in.description else None,
            status=commitment_in.status,
            confidence_score=commitment_in.confidence_score,
            signal_category=commitment_in.signal_category,
            certainty=commitment_in.certainty,
            extracted_deadline_text=(
                commitment_in.extracted_deadline_text.strip()[:120]
                if commitment_in.extracted_deadline_text
                else None
            ),
            source_quote=commitment_in.source_quote.strip(),
            speaker=commitment_in.speaker.strip() if commitment_in.speaker else None,
            timestamp_start=commitment_in.timestamp_start,
            timestamp_end=commitment_in.timestamp_end,
            assignee_id=commitment_in.assignee_id,
            due_date=commitment_in.due_date,
            evidence_hash=ev_hash,
        )
        db.add(commitment)
        try:
            db.commit()
            db.refresh(commitment)
        except IntegrityError as exc:
            db.rollback()
            raise ConflictException(
                "A commitment with this evidence quote already exists for this conversation."
            ) from exc

        return commitment

    @staticmethod
    def update_commitment(
        db: Session,
        workspace_id: uuid.UUID,
        commitment_id: uuid.UUID,
        update_in: CommitmentUpdate,
        user_id: uuid.UUID | None = None,
        role: str | None = None,
    ) -> Commitment:
        """Update commitment fields, founder review decisions, and lifecycle transitions."""
        if role is not None and role not in ("owner", "admin", "member"):
            raise ForbiddenException("You do not have permission to update commitments.")

        # Row-level locking to prevent concurrent race conditions on lifecycle transitions
        stmt = (
            select(Commitment)
            .where(
                Commitment.id == commitment_id,
                Commitment.workspace_id == workspace_id,
            )
            .with_for_update()
        )
        commitment = db.execute(stmt).scalar_one_or_none()
        if not commitment:
            raise NotFoundException("Commitment not found in this workspace.")

        if update_in.status is not None and update_in.status != commitment.status:
            current_status = commitment.status
            new_status = update_in.status

            if new_status not in VALID_COMMITMENT_STATUSES:
                allowed = ", ".join(sorted(VALID_COMMITMENT_STATUSES))
                raise ValidationException(f"Invalid status '{new_status}'. Allowed: {allowed}")

            # Terminal state guard: completed commitments cannot transition to any other state
            if current_status == "completed":
                raise ValidationException(
                    "Completed commitments are final and cannot be transitioned to any other state."
                )

            allowed_transitions = VALID_COMMITMENT_TRANSITIONS.get(current_status, set())
            if new_status not in allowed_transitions:
                allowed_str = ", ".join(sorted(allowed_transitions)) or "none"
                raise ValidationException(
                    f"Invalid state transition from '{current_status}' to '{new_status}'. "
                    f"Allowed transitions from '{current_status}': {allowed_str}."
                )

            # Enforce Role-Based Access Control on Founder Approval / Rejection
            if new_status in ("confirmed", "rejected"):
                if role is not None and role not in ("owner", "admin"):
                    raise ForbiddenException(
                        "Only workspace owners and admins can confirm or reject commitments."
                    )
                commitment.status = new_status
                commitment.reviewed_by_id = user_id
                commitment.reviewed_at = datetime.now(UTC)
            elif current_status == "rejected" and new_status == "inferred":
                # Explicit reopen action
                if role is not None and role not in ("owner", "admin"):
                    raise ForbiddenException(
                        "Only workspace owners and admins can reopen rejected commitments."
                    )
                commitment.status = new_status
                commitment.reviewed_by_id = None
                commitment.reviewed_at = None
            else:
                commitment.status = new_status

        if update_in.title is not None:
            commitment.title = update_in.title.strip()

        if update_in.description is not None:
            desc = update_in.description.strip() if update_in.description else None
            commitment.description = desc

        if update_in.signal_category is not None:
            if update_in.signal_category not in VALID_SIGNAL_CATEGORIES:
                allowed_cats = ", ".join(sorted(VALID_SIGNAL_CATEGORIES))
                raise ValidationException(
                    f"Invalid signal_category '{update_in.signal_category}'. "
                    f"Allowed: {allowed_cats}"
                )
            commitment.signal_category = update_in.signal_category

        if "due_date" in update_in.model_fields_set:
            commitment.due_date = update_in.due_date

        if "assignee_id" in update_in.model_fields_set:
            if update_in.assignee_id is not None:
                CommitmentService._validate_workspace_assignee(
                    db, workspace_id, update_in.assignee_id
                )
                commitment.assignee_id = update_in.assignee_id
            else:
                commitment.assignee_id = None

        if "project_id" in update_in.model_fields_set:
            if update_in.project_id is not None:
                CommitmentService._validate_workspace_project(
                    db, workspace_id, update_in.project_id
                )
                commitment.project_id = update_in.project_id
            else:
                commitment.project_id = None

        db.commit()
        db.refresh(commitment)
        return commitment

    @staticmethod
    async def extract_commitments_from_transcript(
        db: Session,
        workspace_id: uuid.UUID,
        conversation_id: uuid.UUID,
        llm_provider: LLMProvider | None = None,
        role: str | None = None,
    ) -> list[Commitment]:
        """Extract commitments and decisions from conversation transcript using LLM extraction."""
        if role is not None and role not in ("owner", "admin", "member"):
            raise ForbiddenException(
                "You do not have permission to extract commitments in this workspace."
            )

        conversation = ConversationService.get_conversation(db, workspace_id, conversation_id)

        # Retrieve completed transcript
        stmt = (
            select(Transcript)
            .where(
                Transcript.conversation_id == conversation.id,
                Transcript.workspace_id == workspace_id,
                Transcript.status == "completed",
            )
            .order_by(Transcript.created_at.desc())
        )
        transcript = db.execute(stmt).scalars().first()
        if not transcript:
            raise ValidationException(
                "No completed transcript found for this conversation. "
                "Transcription must complete before extracting commitments."
            )

        if not transcript.raw_transcript or not transcript.raw_transcript.strip():
            return []

        provider = llm_provider or get_llm_provider()
        started_at = time.perf_counter()
        extraction_result = await provider.extract_signals(
            transcript_text=transcript.raw_transcript,
            context={"conversation_id": str(conversation_id), "title": conversation.title},
        )
        latency_ms = round((time.perf_counter() - started_at) * 1000, 1)

        segments = (
            transcript.metadata_payload.get("segments")
            if isinstance(transcript.metadata_payload, dict)
            else None
        )
        full_member_map, first_member_map = _load_workspace_member_lookup(db, workspace_id)

        # Retrieve existing fingerprints to ensure idempotency across repeated extractions
        existing_hashes_stmt = select(Commitment.evidence_hash).where(
            Commitment.conversation_id == conversation.id,
            Commitment.evidence_hash.is_not(None),
        )
        existing_hashes = set(db.execute(existing_hashes_stmt).scalars().all())

        extracted_commitments: list[Commitment] = []
        seen_batch_hashes: set[str] = set()

        excluded_item_types = {"question", "suggestion", "completed_action", "uncertain_statement"}
        valid_cats = {"commitment", "decision", "action_item", "progress", "blocker"}

        for signal in extraction_result.signals:
            # Rule: Questions, suggestions, and completed actions must not become commitments
            if signal.item_type in excluded_item_types:
                continue

            if signal.category.lower() not in valid_cats:
                continue

            if not signal.source_quote or not signal.source_quote.strip():
                continue

            quote_text = signal.source_quote.strip()
            if quote_text not in transcript.raw_transcript:
                logger.warning(
                    f"Discarding candidate commitment '{signal.statement}': "
                    "source quote not found verbatim in transcript."
                )
                continue

            safe_title = signal.statement.strip()[:255]
            if not safe_title:
                continue

            ev_hash = compute_evidence_hash(conversation.id, quote_text, safe_title)

            # Skip duplicate if already present in DB or earlier in current extraction batch
            if ev_hash in existing_hashes or ev_hash in seen_batch_hashes:
                continue
            seen_batch_hashes.add(ev_hash)

            desc = (
                signal.suggested_action.strip()
                if signal.suggested_action
                else (signal.evidence_explanation.strip() if signal.evidence_explanation else None)
            )

            seg_start, seg_end, seg_speaker = _resolve_segment_evidence(quote_text, segments)
            ts_start = signal.timestamp_start if signal.timestamp_start is not None else seg_start
            ts_end = signal.timestamp_end if signal.timestamp_end is not None else seg_end
            raw_speaker = (
                signal.source_speaker.strip()
                if signal.source_speaker and signal.source_speaker.strip()
                else seg_speaker
            )
            safe_speaker = raw_speaker[:100] if raw_speaker else None

            assignee_id: uuid.UUID | None = None
            if signal.owner and signal.owner.strip():
                norm_owner = " ".join(signal.owner.lower().split())
                assignee_id = full_member_map.get(norm_owner) or first_member_map.get(norm_owner)

            parsed_due_date = _parse_explicit_due_date(signal.deadline)
            raw_deadline = (
                signal.deadline.strip()[:120]
                if signal.deadline and signal.deadline.strip()
                else None
            )
            norm_category = (signal.category or "commitment").strip().lower()
            if norm_category not in VALID_SIGNAL_CATEGORIES:
                norm_category = "commitment"
            norm_certainty = (signal.certainty or "inferred").strip().lower()
            if norm_certainty not in VALID_CERTAINTIES:
                norm_certainty = "inferred"

            new_commitment = Commitment(
                workspace_id=workspace_id,
                conversation_id=conversation.id,
                title=safe_title,
                description=desc,
                # Principle 4: Inferred until founder explicitly confirms
                status="inferred",
                confidence_score=signal.confidence,
                signal_category=norm_category,
                certainty=norm_certainty,
                extracted_deadline_text=raw_deadline,
                source_quote=quote_text,
                speaker=safe_speaker,
                timestamp_start=ts_start,
                timestamp_end=ts_end,
                assignee_id=assignee_id,
                due_date=parsed_due_date,
                evidence_hash=ev_hash,
            )
            db.add(new_commitment)
            extracted_commitments.append(new_commitment)

        logger.info(
            "Extraction telemetry: workspace=%s conversation=%s provider=%s model=%s "
            "latency_ms=%.1f candidate_signals=%d persisted=%d usage=%s",
            workspace_id,
            conversation_id,
            extraction_result.provider,
            extraction_result.model_name,
            latency_ms,
            len(extraction_result.signals),
            len(extracted_commitments),
            (extraction_result.metadata or {}).get("usage"),
        )

        if extracted_commitments:
            try:
                db.commit()
                for item in extracted_commitments:
                    db.refresh(item)
            except IntegrityError as exc:
                db.rollback()
                err_msg = str(getattr(exc, "orig", exc)).lower()
                pgcode = getattr(getattr(exc, "orig", None), "pgcode", None)
                is_unique_violation = (
                    pgcode == "23505"
                    or "uq_commitments_conv_evidence_hash" in err_msg
                    or "evidence_hash" in err_msg
                    or "unique constraint" in err_msg
                )
                if is_unique_violation:
                    # Idempotency race: another worker/request committed concurrently
                    return list(
                        CommitmentService.list_commitments(db, workspace_id, conversation_id)
                    )
                # Unrelated database integrity failure must be re-raised
                raise

        return extracted_commitments

    @staticmethod
    def bulk_review_commitments(
        db: Session,
        workspace_id: uuid.UUID,
        review_in: BulkCommitmentReviewRequest,
        user_id: uuid.UUID | None = None,
        role: str | None = None,
    ) -> list[Commitment]:
        """Batch-confirm, reject, or reopen commitments with atomic validation and RBAC."""
        if role is not None and role not in ("owner", "admin"):
            raise ForbiddenException(
                "Only workspace owners and admins can bulk-review commitments."
            )

        if review_in.project_id is not None:
            CommitmentService._validate_workspace_project(db, workspace_id, review_in.project_id)
        if review_in.assignee_id is not None:
            CommitmentService._validate_workspace_assignee(
                db, workspace_id, review_in.assignee_id
            )

        unique_ids = list(dict.fromkeys(review_in.commitment_ids))
        stmt = (
            select(Commitment)
            .where(
                Commitment.workspace_id == workspace_id,
                Commitment.id.in_(unique_ids),
            )
            .with_for_update()
        )
        rows = list(db.execute(stmt).scalars().all())
        by_id = {c.id: c for c in rows}
        if len(by_id) != len(unique_ids):
            raise NotFoundException("One or more commitments were not found in this workspace.")

        now = datetime.now(UTC)
        updated: list[Commitment] = []
        for cid in unique_ids:
            commitment = by_id[cid]
            target_status = review_in.status
            if target_status != commitment.status:
                allowed = VALID_COMMITMENT_TRANSITIONS.get(commitment.status, set())
                if target_status not in allowed:
                    allowed_str = ", ".join(sorted(allowed)) or "none"
                    raise ValidationException(
                        f"Cannot transition commitment '{commitment.title}' from "
                        f"'{commitment.status}' to '{target_status}' (allowed: {allowed_str})."
                    )
                commitment.status = target_status
                if target_status in ("confirmed", "rejected"):
                    commitment.reviewed_by_id = user_id
                    commitment.reviewed_at = now
                elif target_status == "inferred":
                    commitment.reviewed_by_id = None
                    commitment.reviewed_at = None

            if review_in.project_id is not None:
                commitment.project_id = review_in.project_id
            if review_in.assignee_id is not None:
                commitment.assignee_id = review_in.assignee_id
            updated.append(commitment)

        db.commit()
        for item in updated:
            db.refresh(item)
        return updated

    @staticmethod
    def get_commitment_health_summary(
        db: Session,
        workspace_id: uuid.UUID,
        stale_days: int = 7,
    ) -> CommitmentHealthSummary:
        """Compute overdue, stale, blocker, and pending-review counts for a workspace."""
        now = datetime.now(UTC)
        stale_cutoff = now - timedelta(days=stale_days)

        overdue_count = (
            db.execute(
                select(func.count(Commitment.id)).where(
                    Commitment.workspace_id == workspace_id,
                    Commitment.status.in_(("confirmed", "in_progress")),
                    Commitment.due_date.is_not(None),
                    Commitment.due_date < now,
                )
            ).scalar_one()
            or 0
        )
        stale_count = (
            db.execute(
                select(func.count(Commitment.id)).where(
                    Commitment.workspace_id == workspace_id,
                    Commitment.status.in_(("confirmed", "in_progress")),
                    Commitment.updated_at < stale_cutoff,
                )
            ).scalar_one()
            or 0
        )
        pending_review_count = (
            db.execute(
                select(func.count(Commitment.id)).where(
                    Commitment.workspace_id == workspace_id,
                    Commitment.status == "inferred",
                )
            ).scalar_one()
            or 0
        )
        blocker_count = (
            db.execute(
                select(func.count(Commitment.id)).where(
                    Commitment.workspace_id == workspace_id,
                    Commitment.signal_category == "blocker",
                    Commitment.status.in_(("inferred", "confirmed", "in_progress")),
                )
            ).scalar_one()
            or 0
        )
        total_open_count = (
            db.execute(
                select(func.count(Commitment.id)).where(
                    Commitment.workspace_id == workspace_id,
                    Commitment.status.in_(("inferred", "confirmed", "in_progress")),
                )
            ).scalar_one()
            or 0
        )

        return CommitmentHealthSummary(
            overdue_count=int(overdue_count),
            stale_count=int(stale_count),
            pending_review_count=int(pending_review_count),
            blocker_count=int(blocker_count),
            total_open_count=int(total_open_count),
        )

    @staticmethod
    def delete_commitment(
        db: Session,
        workspace_id: uuid.UUID,
        commitment_id: uuid.UUID,
        role: str | None = None,
    ) -> None:
        """Delete a commitment record. Restricted to workspace owners and admins."""
        if role is not None and role not in ("owner", "admin"):
            raise ForbiddenException("Only workspace owners and admins can delete commitments.")

        commitment = CommitmentService.get_commitment(db, workspace_id, commitment_id)
        db.delete(commitment)
        db.commit()
