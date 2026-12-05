"""Read-only draft list and guarded in-place editing (task 017d1).

Listing needs CRM_READ; editing needs CRM_WRITE. The service decides whether
a draft is editable — status 'draft' with no approval attached — so the UI
cannot widen that rule. Nothing here sends a message or changes an approval.
"""

from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from travelos.api.deps import AuthContext, get_audit_writer, get_db, require
from travelos.core.audit import Actor, AuditWriter
from travelos.inquiry.drafts import (
    DEFAULT_LIMIT,
    MAX_BODY_CHARS,
    MAX_LIMIT,
    DraftNotEditableError,
    DraftNotFoundError,
    DraftOut,
    DraftService,
    DraftUnchangedError,
    DraftValidationError,
)
from travelos.security.permissions import Permission

router = APIRouter(prefix="/drafts", tags=["drafts"])

DraftStatus = Literal["draft", "approved", "rejected", "sent"]
DraftKind = Literal["clarification", "acknowledgement", "sales_reply"]

_ERROR_STATUS: dict[type[Exception], tuple[int, str]] = {
    DraftNotFoundError: (status.HTTP_404_NOT_FOUND, "draft_not_found"),
    DraftNotEditableError: (status.HTTP_409_CONFLICT, "draft_not_editable"),
    DraftValidationError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_draft_body"),
    DraftUnchangedError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "draft_unchanged"),
}


class DraftEditRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    body: Annotated[str, Field(min_length=1, max_length=MAX_BODY_CHARS)]


def _http_error(exc: Exception) -> HTTPException:
    for kind, (code, detail) in _ERROR_STATUS.items():
        if isinstance(exc, kind):
            return HTTPException(status_code=code, detail=detail)
    return HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="draft_error")


@router.get("", response_model=list[DraftOut])
def list_drafts(
    auth: Annotated[AuthContext, Depends(require(Permission.CRM_READ))],
    db: Annotated[Session, Depends(get_db)],
    draft_status: Annotated[DraftStatus | None, Query(alias="status")] = None,
    kind: Annotated[DraftKind | None, Query(max_length=30)] = None,
    inquiry_id: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
) -> list[DraftOut]:
    rows = DraftService(db, tenant_id=auth.user.tenant_id).list_drafts(
        status=draft_status,
        kind=kind,
        inquiry_id=inquiry_id,
        limit=limit,
    )
    return [DraftOut.from_model(row) for row in rows]


@router.patch("/{draft_id}", response_model=DraftOut)
def edit_draft(
    draft_id: UUID,
    payload: DraftEditRequest,
    auth: Annotated[AuthContext, Depends(require(Permission.CRM_WRITE))],
    db: Annotated[Session, Depends(get_db)],
    audit: Annotated[AuditWriter, Depends(get_audit_writer)],
) -> DraftOut:
    service = DraftService(db, tenant_id=auth.user.tenant_id, audit=audit)
    try:
        row = service.edit(draft_id, body=payload.body, actor=Actor.user(auth.user.id))
    except (
        DraftNotFoundError,
        DraftNotEditableError,
        DraftValidationError,
        DraftUnchangedError,
    ) as exc:
        raise _http_error(exc) from exc
    db.commit()
    return DraftOut.from_model(row)
