import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.commitment import Commitment
from app.models.conversation import Conversation
from app.providers.timbre.base import TTSResult, get_tts_provider
from app.schemas.briefing import (
    BriefingCommitmentItem,
    BriefingResponse,
    RecurringCommitmentThread,
)
from app.services.commitment_service import CommitmentService, normalize_action_tokens


def _token_jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    union = a | b
    return len(a & b) / len(union) if union else 0.0


class BriefingService:
    """Evidence-backed Founder Operating Digest and cross-conversation thread detection."""

    @staticmethod
    def generate_briefing(
        db: Session,
        workspace_id: uuid.UUID,
        stale_days: int = 7,
    ) -> BriefingResponse:
        now = datetime.now(UTC)
        health = CommitmentService.get_commitment_health_summary(
            db=db,
            workspace_id=workspace_id,
            stale_days=stale_days,
        )

        rows = db.execute(
            select(Commitment, Conversation.title)
            .join(Conversation, Commitment.conversation_id == Conversation.id)
            .where(
                Commitment.workspace_id == workspace_id,
                Commitment.status.in_(("inferred", "confirmed", "in_progress")),
            )
            .order_by(Commitment.created_at.desc())
            .limit(200)
        ).all()

        pending_review: list[BriefingCommitmentItem] = []
        overdue: list[BriefingCommitmentItem] = []
        blockers: list[BriefingCommitmentItem] = []
        items_with_tokens: list[tuple[BriefingCommitmentItem, set[str]]] = []

        for comm, conv_title in rows:
            item = BriefingCommitmentItem(
                id=comm.id,
                conversation_id=comm.conversation_id,
                conversation_title=conv_title,
                title=comm.title,
                status=comm.status,
                signal_category=comm.signal_category,
                extracted_deadline_text=comm.extracted_deadline_text,
                due_date=comm.due_date,
                speaker=comm.speaker,
                source_quote=comm.source_quote,
            )
            if comm.status == "inferred":
                pending_review.append(item)
            if (
                comm.status in ("confirmed", "in_progress")
                and comm.due_date is not None
                and comm.due_date.replace(tzinfo=comm.due_date.tzinfo or UTC) < now
            ):
                overdue.append(item)
            if comm.signal_category == "blocker":
                blockers.append(item)

            tokens = set(normalize_action_tokens(comm.title).split())
            if len(tokens) >= 2:
                items_with_tokens.append((item, tokens))

        # Detect recurring or repeated threads across distinct conversations
        recurring_threads: list[RecurringCommitmentThread] = []
        visited: set[uuid.UUID] = set()
        for idx, (seed_item, seed_tokens) in enumerate(items_with_tokens):
            if seed_item.id in visited:
                continue
            cluster: list[BriefingCommitmentItem] = [seed_item]
            conv_ids = {seed_item.conversation_id}
            for other_item, other_tokens in items_with_tokens[idx + 1 :]:
                if other_item.id in visited:
                    continue
                if _token_jaccard(seed_tokens, other_tokens) >= 0.45:
                    cluster.append(other_item)
                    conv_ids.add(other_item.conversation_id)

            if len(conv_ids) >= 2:
                for member in cluster:
                    visited.add(member.id)
                recurring_threads.append(
                    RecurringCommitmentThread(
                        topic_key=" ".join(sorted(seed_tokens)[:4]),
                        conversation_count=len(conv_ids),
                        items=cluster,
                    )
                )

        # Build concise factual briefing text
        stale_cutoff = now - timedelta(days=stale_days)
        stale_hint = (
            f" {health.stale_count} confirmed item(s) have had no updates since "
            f"{stale_cutoff.date().isoformat()}."
            if health.stale_count > 0
            else ""
        )
        parts = [
            f"FounderSignal Operating Digest: {health.total_open_count} open signal(s).",
            f"{health.pending_review_count} item(s) await founder approval.",
        ]
        if health.overdue_count > 0:
            parts.append(
                f"{health.overdue_count} commitment(s) are overdue, "
                f"starting with '{overdue[0].title}' from {overdue[0].conversation_title}."
            )
        if health.blocker_count > 0 and blockers:
            parts.append(
                f"{health.blocker_count} active blocker(s) flagged, "
                f"including '{blockers[0].title}'."
            )
        if recurring_threads:
            parts.append(
                f"{len(recurring_threads)} recurring topic(s) appeared across "
                "multiple conversations."
            )
        if stale_hint:
            parts.append(stale_hint.strip())

        return BriefingResponse(
            workspace_id=workspace_id,
            generated_at=now,
            health=health,
            pending_review=pending_review[:10],
            overdue=overdue[:10],
            blockers=blockers[:10],
            recurring_threads=recurring_threads[:5],
            briefing_text=" ".join(parts),
        )

    @staticmethod
    async def synthesize_briefing_audio(
        db: Session,
        workspace_id: uuid.UUID,
        voice_id: str = "default",
    ) -> TTSResult:
        briefing = BriefingService.generate_briefing(db=db, workspace_id=workspace_id)
        tts = get_tts_provider()
        return await tts.synthesize_speech(text=briefing.briefing_text, voice_id=voice_id)
