import io
import tempfile
import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from app.core.database import SessionLocal
from app.core.storage.local import LocalStorageAdapter
from app.models.audio_asset import AudioAsset
from app.models.commitment import Commitment
from app.models.conversation import Conversation
from app.models.transcript import Transcript
from app.models.transcription_job import TranscriptionJob
from app.providers.stt.base import STTProvider, STTResult, TranscriptSegment
from app.workers.transcription_worker import TranscriptionWorker
from tests.test_conversations import create_minimal_wav_bytes
from tests.test_workspaces import create_authenticated_user


def test_workspace_auto_extract_flag_and_update_rbac(client: TestClient) -> None:
    """Workspace defaults auto_extract_commitments=True and allows owner toggle."""
    _email, token, ws_id = create_authenticated_user(client)
    ws_res = client.get(f"/api/v1/workspaces/{ws_id}", headers={"Authorization": f"Bearer {token}"})
    assert ws_res.status_code == 200
    assert ws_res.json()["auto_extract_commitments"] is True

    upd_res = client.patch(
        f"/api/v1/workspaces/{ws_id}",
        headers={"Authorization": f"Bearer {token}"},
        json={"auto_extract_commitments": False},
    )
    assert upd_res.status_code == 200
    assert upd_res.json()["auto_extract_commitments"] is False


@pytest.mark.asyncio
async def test_worker_auto_extracts_commitments_after_stt_when_enabled(
    client: TestClient,
) -> None:
    """TranscriptionWorker automatically runs commitment extraction when workspace enables it."""
    _email, token, ws_id_str = create_authenticated_user(client)
    ws_id = uuid.UUID(ws_id_str)

    conv_res = client.post(
        f"/api/v1/workspaces/{ws_id}/conversations",
        headers={"Authorization": f"Bearer {token}"},
        json={"title": "Worker Auto Extract Sync", "conversation_type": "meeting"},
    )
    assert conv_res.status_code == 201
    conv_id = uuid.UUID(conv_res.json()["id"])

    wav_bytes = create_minimal_wav_bytes()

    class MatchingSTTProvider(STTProvider):
        @property
        def provider_name(self) -> str:
            return "mock_gnani_prisma"

        @property
        def is_mock(self) -> bool:
            return True

        async def transcribe_sync(
            self, audio_bytes: bytes, filename: str = "audio.wav", language: str = "indic-auto"
        ) -> STTResult:
            return STTResult(
                provider="mock_gnani_prisma",
                is_mock=True,
                model="prisma-v3.0",
                language="en-IN",
                full_transcript=(
                    "Founder: Let's ensure the onboarding flow is ready by Thursday "
                    "before client review."
                ),
                total_duration=8.0,
                segments=[
                    TranscriptSegment(
                        start_time=1.0,
                        end_time=7.5,
                        speaker="Founder",
                        text=(
                            "Let's ensure the onboarding flow is ready by Thursday "
                            "before client review."
                        ),
                        confidence=0.95,
                    )
                ],
            )

        async def create_batch_job(
            self,
            audio_bytes: bytes,
            filename: str = "audio.wav",
            language: str = "indic-auto",
            with_diarization: bool = True,
        ) -> str:
            return "batch-1"

        async def start_batch_job(self, external_job_id: str) -> None:
            return None

        async def get_batch_job_status(self, external_job_id: str):  # type: ignore[no-untyped-def]
            raise NotImplementedError

        async def fetch_batch_transcript(self, external_job_id: str) -> STTResult:
            raise NotImplementedError

        async def cancel_batch_job(self, external_job_id: str) -> None:
            return None

    with tempfile.TemporaryDirectory() as tmpdir:
        storage = LocalStorageAdapter(base_directory=tmpdir)
        asset_id = uuid.uuid4()
        storage_key, file_size, mime_type, _sha = await storage.save_file(
            workspace_id=str(ws_id),
            asset_id=str(asset_id),
            original_filename="auto.wav",
            file_obj=io.BytesIO(wav_bytes),
        )
        with SessionLocal() as db:
            asset = AudioAsset(
                id=asset_id,
                workspace_id=ws_id,
                conversation_id=conv_id,
                file_name="auto.wav",
                storage_path=storage_key,
                file_size_bytes=file_size,
                mime_type=mime_type,
                checksum_sha256=_sha,
                duration_seconds=8.0,
                status="uploaded",
            )
            db.add(asset)
            db.flush()
            job = TranscriptionJob(
                workspace_id=ws_id,
                conversation_id=conv_id,
                audio_asset_id=asset.id,
                provider="mock_gnani_prisma",
                model="prisma-v3.0",
                job_type="rest",
                status="queued",
                language_code="indic-auto",
            )
            db.add(job)
            db.commit()

            worker = TranscriptionWorker(
                session_factory=SessionLocal,
                provider=MatchingSTTProvider(),
                storage=storage,
            )
            await worker.run_once_async(db)

    comm_res = client.get(
        f"/api/v1/workspaces/{ws_id}/conversations/{conv_id}/commitments",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert comm_res.status_code == 200
    items = comm_res.json()
    assert len(items) == 1
    assert items[0]["status"] == "inferred"
    assert items[0]["timestamp_start"] == 1.0
    assert items[0]["timestamp_end"] == 7.5
    assert items[0]["signal_category"] == "commitment"

    # Now disable auto_extract_commitments and verify worker skips extraction
    client.patch(
        f"/api/v1/workspaces/{ws_id}",
        headers={"Authorization": f"Bearer {token}"},
        json={"auto_extract_commitments": False},
    )
    with patch(
        "app.workers.transcription_worker.CommitmentService.extract_commitments_from_transcript",
        new_callable=AsyncMock,
    ) as mock_extract:
        with SessionLocal() as db:
            conv_2 = Conversation(
                workspace_id=ws_id,
                title="Disabled Auto Extract",
                conversation_type="meeting",
            )
            db.add(conv_2)
            db.flush()
            t = Transcript(
                workspace_id=ws_id,
                conversation_id=conv_2.id,
                provider="mock_gnani_prisma",
                raw_transcript="Short meeting.",
                status="completed",
            )
            db.add(t)
            db.flush()
            fake_job = TranscriptionJob(
                workspace_id=ws_id,
                conversation_id=conv_2.id,
                audio_asset_id=uuid.uuid4(),
                provider="mock_gnani_prisma",
                model="prisma-v3.0",
                job_type="rest",
                status="completed",
                language_code="indic-auto",
            )
            worker = TranscriptionWorker(session_factory=SessionLocal)
            await worker._maybe_auto_extract_commitments(db, fake_job, t)
            mock_extract.assert_not_called()


def test_bulk_review_category_filter_health_and_briefing(client: TestClient) -> None:
    """Verify bulk review, category/overdue filters, health metrics, briefing, and TTS audio."""
    _email, token, ws_id_str = create_authenticated_user(client)
    ws_id = uuid.UUID(ws_id_str)
    headers = {"Authorization": f"Bearer {token}"}

    # Create project
    proj_res = client.post(
        f"/api/v1/workspaces/{ws_id}/projects",
        headers=headers,
        json={"name": "Q4 Launch"},
    )
    assert proj_res.status_code == 201
    project_id = proj_res.json()["id"]

    # Create two conversations to test cross-meeting recurring threads
    c1 = client.post(
        f"/api/v1/workspaces/{ws_id}/conversations",
        headers=headers,
        json={"title": "Monday Kickoff", "conversation_type": "meeting"},
    ).json()["id"]
    c2 = client.post(
        f"/api/v1/workspaces/{ws_id}/conversations",
        headers=headers,
        json={"title": "Thursday Sync", "conversation_type": "meeting"},
    ).json()["id"]

    past_due = (datetime.now(UTC) - timedelta(days=2)).isoformat()

    r1 = client.post(
        f"/api/v1/workspaces/{ws_id}/conversations/{c1}/commitments",
        headers=headers,
        json={
            "title": "Finalize enterprise security questionnaire",
            "source_quote": "I will finalize the enterprise security questionnaire.",
            "signal_category": "commitment",
            "certainty": "confirmed_fact",
            "extracted_deadline_text": "yesterday",
            "due_date": past_due,
        },
    ).json()

    r2 = client.post(
        f"/api/v1/workspaces/{ws_id}/conversations/{c2}/commitments",
        headers=headers,
        json={
            "title": "Complete enterprise security questionnaire review",
            "source_quote": "We need to complete enterprise security questionnaire review.",
            "signal_category": "blocker",
            "certainty": "confirmed_fact",
            "extracted_deadline_text": "Friday 5 PM",
        },
    ).json()

    # Category filter
    blockers_res = client.get(
        f"/api/v1/workspaces/{ws_id}/commitments?category=blocker",
        headers=headers,
    )
    assert blockers_res.status_code == 200
    assert len(blockers_res.json()) == 1
    assert blockers_res.json()[0]["id"] == r2["id"]
    assert blockers_res.json()[0]["extracted_deadline_text"] == "Friday 5 PM"

    # Bulk confirm both and assign to project
    bulk_res = client.post(
        f"/api/v1/workspaces/{ws_id}/commitments/bulk-review",
        headers=headers,
        json={
            "commitment_ids": [r1["id"], r2["id"]],
            "status": "confirmed",
            "project_id": project_id,
        },
    )
    assert bulk_res.status_code == 200
    bulk_items = bulk_res.json()
    assert all(
        item["status"] == "confirmed" and item["project_id"] == project_id
        for item in bulk_items
    )

    # Mark r1 stale (>7 days ago) in DB to verify stale_count too
    with SessionLocal() as db:
        c_row = db.get(Commitment, uuid.UUID(r1["id"]))
        assert c_row is not None
        c_row.updated_at = datetime.now(UTC) - timedelta(days=10)
        db.commit()

    # Overdue filter
    overdue_res = client.get(
        f"/api/v1/workspaces/{ws_id}/commitments?overdue_only=true",
        headers=headers,
    )
    assert overdue_res.status_code == 200
    assert len(overdue_res.json()) == 1
    assert overdue_res.json()[0]["id"] == r1["id"]

    # Health summary
    health_res = client.get(
        f"/api/v1/workspaces/{ws_id}/commitments/health",
        headers=headers,
    )
    assert health_res.status_code == 200
    health = health_res.json()
    assert health["overdue_count"] == 1
    assert health["blocker_count"] == 1
    assert health["pending_review_count"] == 0
    assert health["total_open_count"] == 2

    # Briefing & recurring threads
    briefing_res = client.get(
        f"/api/v1/workspaces/{ws_id}/briefing",
        headers=headers,
    )
    assert briefing_res.status_code == 200
    briefing = briefing_res.json()
    assert len(briefing["overdue"]) == 1
    assert len(briefing["blockers"]) == 1
    assert len(briefing["recurring_threads"]) == 1
    assert briefing["recurring_threads"][0]["conversation_count"] == 2
    assert "overdue" in briefing["briefing_text"].lower()

    # Briefing Audio (Mock Timbre TTS)
    audio_res = client.post(
        f"/api/v1/workspaces/{ws_id}/briefing/audio",
        headers=headers,
    )
    assert audio_res.status_code == 200
    assert audio_res.headers["content-type"].startswith("audio/mpeg")
    assert len(audio_res.content) > 0
