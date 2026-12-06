from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_workspace_context, get_db
from app.models.workspace import Workspace
from app.schemas.briefing import BriefingResponse
from app.services.briefing_service import BriefingService

router = APIRouter()


@router.get(
    "/workspaces/{workspace_id}/briefing",
    response_model=BriefingResponse,
)
def get_workspace_briefing(
    workspace_context: Annotated[tuple[Workspace, str], Depends(get_current_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> BriefingResponse:
    """Return an evidence-backed digest of pending reviews, overdue items, blockers, and threads."""
    workspace, _role = workspace_context
    return BriefingService.generate_briefing(db=db, workspace_id=workspace.id)


@router.post("/workspaces/{workspace_id}/briefing/audio")
async def synthesize_workspace_briefing_audio(
    workspace_context: Annotated[tuple[Workspace, str], Depends(get_current_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
    voice_id: str = Query("default", max_length=50),
) -> Response:
    """Synthesize the workspace founder digest into MP3 audio via Timbre TTS."""
    workspace, _role = workspace_context
    try:
        tts_result = await BriefingService.synthesize_briefing_audio(
            db=db,
            workspace_id=workspace.id,
            voice_id=voice_id,
        )
    except NotImplementedError as exc:
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail=str(exc),
        ) from exc

    media_type = "audio/mpeg" if tts_result.audio_format == "mp3" else "audio/wav"
    return Response(
        content=tts_result.audio_bytes,
        media_type=media_type,
        headers={
            "X-TTS-Provider": tts_result.provider,
            "X-TTS-Is-Mock": str(tts_result.is_mock).lower(),
        },
    )
