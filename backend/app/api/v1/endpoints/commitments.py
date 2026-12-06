import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_current_workspace_context, get_db
from app.models.user import User
from app.models.workspace import Workspace
from app.schemas.commitment import (
    BulkCommitmentReviewRequest,
    CommitmentCreate,
    CommitmentHealthSummary,
    CommitmentResponse,
    CommitmentUpdate,
)
from app.services.commitment_service import CommitmentService

router = APIRouter()


@router.get(
    "/workspaces/{workspace_id}/commitments",
    response_model=list[CommitmentResponse],
)
def list_workspace_commitments(
    workspace_context: Annotated[tuple[Workspace, str], Depends(get_current_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
    status: str | None = Query(None, description="Optional status filter"),
    project_id: uuid.UUID | None = Query(None, description="Optional project filter"),
    category: str | None = Query(None, description="Optional signal category filter"),
    overdue_only: bool = Query(False, description="Only return overdue open commitments"),
    limit: int = Query(100, ge=1, le=500, description="Page limit"),
    offset: int = Query(0, ge=0, description="Page offset"),
) -> list[CommitmentResponse]:
    """List commitments across workspace with optional filters and pagination."""
    workspace, _role = workspace_context
    commitments = CommitmentService.list_workspace_commitments(
        db=db,
        workspace_id=workspace.id,
        status=status,
        project_id=project_id,
        category=category,
        overdue_only=overdue_only,
        limit=limit,
        offset=offset,
    )
    return [CommitmentResponse.model_validate(c) for c in commitments]


@router.get(
    "/workspaces/{workspace_id}/commitments/health",
    response_model=CommitmentHealthSummary,
)
def get_workspace_commitment_health(
    workspace_context: Annotated[tuple[Workspace, str], Depends(get_current_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> CommitmentHealthSummary:
    """Return overdue, stale, blocker, and pending-review counts for the workspace."""
    workspace, _role = workspace_context
    return CommitmentService.get_commitment_health_summary(db=db, workspace_id=workspace.id)


@router.post(
    "/workspaces/{workspace_id}/commitments/bulk-review",
    response_model=list[CommitmentResponse],
)
def bulk_review_commitments(
    review_in: BulkCommitmentReviewRequest,
    workspace_context: Annotated[tuple[Workspace, str], Depends(get_current_workspace_context)],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[CommitmentResponse]:
    """Batch-approve, reject, or reopen commitments (owner and admin only)."""
    workspace, role = workspace_context
    updated = CommitmentService.bulk_review_commitments(
        db=db,
        workspace_id=workspace.id,
        review_in=review_in,
        user_id=current_user.id,
        role=role,
    )
    return [CommitmentResponse.model_validate(c) for c in updated]


@router.get(
    "/workspaces/{workspace_id}/conversations/{conversation_id}/commitments",
    response_model=list[CommitmentResponse],
)
def list_conversation_commitments(
    conversation_id: uuid.UUID,
    workspace_context: Annotated[tuple[Workspace, str], Depends(get_current_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> list[CommitmentResponse]:
    """List all extracted and manual commitments for a conversation."""
    workspace, _role = workspace_context
    commitments = CommitmentService.list_commitments(
        db=db,
        workspace_id=workspace.id,
        conversation_id=conversation_id,
    )
    return [CommitmentResponse.model_validate(c) for c in commitments]


@router.post(
    "/workspaces/{workspace_id}/conversations/{conversation_id}/commitments",
    response_model=CommitmentResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_commitment(
    conversation_id: uuid.UUID,
    commitment_in: CommitmentCreate,
    workspace_context: Annotated[tuple[Workspace, str], Depends(get_current_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> CommitmentResponse:
    """Manually add a verified commitment with source quotation."""
    workspace, role = workspace_context
    commitment = CommitmentService.create_commitment(
        db=db,
        workspace_id=workspace.id,
        conversation_id=conversation_id,
        commitment_in=commitment_in,
        role=role,
    )
    return CommitmentResponse.model_validate(commitment)


@router.post(
    "/workspaces/{workspace_id}/conversations/{conversation_id}/commitments/extract",
    response_model=list[CommitmentResponse],
    status_code=status.HTTP_201_CREATED,
)
async def extract_commitments_from_transcript(
    conversation_id: uuid.UUID,
    workspace_context: Annotated[tuple[Workspace, str], Depends(get_current_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> list[CommitmentResponse]:
    """Trigger AI structured extraction of commitments from the conversation's transcript."""
    workspace, role = workspace_context
    commitments = await CommitmentService.extract_commitments_from_transcript(
        db=db,
        workspace_id=workspace.id,
        conversation_id=conversation_id,
        role=role,
    )
    return [CommitmentResponse.model_validate(c) for c in commitments]


@router.patch(
    "/workspaces/{workspace_id}/commitments/{commitment_id}",
    response_model=CommitmentResponse,
)
def update_commitment(
    commitment_id: uuid.UUID,
    update_in: CommitmentUpdate,
    workspace_context: Annotated[tuple[Workspace, str], Depends(get_current_workspace_context)],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> CommitmentResponse:
    """Update a commitment's status (confirm, reject, complete) or details with role validation."""
    workspace, role = workspace_context
    commitment = CommitmentService.update_commitment(
        db=db,
        workspace_id=workspace.id,
        commitment_id=commitment_id,
        update_in=update_in,
        user_id=current_user.id,
        role=role,
    )
    return CommitmentResponse.model_validate(commitment)


@router.delete(
    "/workspaces/{workspace_id}/commitments/{commitment_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_commitment(
    commitment_id: uuid.UUID,
    workspace_context: Annotated[tuple[Workspace, str], Depends(get_current_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> None:
    """Delete a commitment. Only workspace owners and admins are authorized."""
    workspace, role = workspace_context
    CommitmentService.delete_commitment(
        db=db,
        workspace_id=workspace.id,
        commitment_id=commitment_id,
        role=role,
    )
