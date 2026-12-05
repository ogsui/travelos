"""Read and safely edit customer-facing drafts (task 017d1).

Drafts are created by the inquiry/approval flows and are never sent from this
module. An edit is allowed only for a plain draft with no approval attached:
once a person or policy has approved text, changing it here would invalidate
that decision. Audit rows record that an edit happened and how long the text
was, never the text itself (it is customer data and encrypted at rest).
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session

from travelos.core.audit import Actor, AuditWriter
from travelos.core.db import DEFAULT_TENANT_ID
from travelos.inquiry.errors import InquiryError
from travelos.inquiry.models import MessageDraft

MAX_BODY_CHARS = 4_000
MAX_LIMIT = 200
DEFAULT_LIMIT = 50


class DraftError(InquiryError):
    """Base class for expected draft failures."""


class DraftNotFoundError(DraftError):
    """No draft with that id exists for the tenant."""


class DraftNotEditableError(DraftError):
    """The draft is sent, decided or tied to an approval."""


class DraftValidationError(DraftError):
    """The replacement body is blank, too long or has control characters."""


class DraftUnchangedError(DraftError):
    """The replacement body is identical to the stored one."""


class DraftOut(BaseModel):
    """One draft, with the server's answer to 'may I edit this?'."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    inquiry_id: UUID
    conversation_id: UUID | None
    contact_id: UUID | None
    approval_id: UUID | None
    channel: str
    kind: str
    body: str
    question_codes: list[str]
    status: str
    created_by: UUID | None
    created_at: datetime
    sent_at: datetime | None
    editable: bool

    @classmethod
    def from_model(cls, row: MessageDraft) -> DraftOut:
        return cls(
            id=row.id,
            inquiry_id=row.inquiry_id,
            conversation_id=row.conversation_id,
            contact_id=row.contact_id,
            approval_id=row.approval_id,
            channel=row.channel,
            kind=row.kind,
            body=row.body,
            question_codes=list(row.question_codes),
            status=row.status,
            created_by=row.created_by,
            created_at=row.created_at,
            sent_at=row.sent_at,
            editable=is_editable(row),
        )


def is_editable(row: MessageDraft) -> bool:
    """Only a plain, unsent draft with no approval can be edited here."""

    return row.status == "draft" and row.approval_id is None and row.sent_at is None


def clean_body(body: str) -> str:
    """Validate a replacement without changing its meaning."""

    if not isinstance(body, str):
        raise DraftValidationError("the body must be text")
    value = body.strip()
    if not value:
        raise DraftValidationError("the body must not be blank")
    if len(value) > MAX_BODY_CHARS:
        raise DraftValidationError(f"the body must be at most {MAX_BODY_CHARS} characters")
    if any(ord(char) < 32 and char not in "\n\t" for char in value):
        raise DraftValidationError("the body must not contain control characters")
    return value


class DraftService:
    """Tenant-scoped reads and audited edits of message drafts."""

    def __init__(
        self,
        db: Session,
        *,
        tenant_id: UUID = DEFAULT_TENANT_ID,
        audit: AuditWriter | None = None,
    ) -> None:
        self._db = db
        self._tenant_id = tenant_id
        self._audit = audit or AuditWriter()

    def list_drafts(
        self,
        *,
        status: str | None = None,
        kind: str | None = None,
        inquiry_id: UUID | None = None,
        limit: int = DEFAULT_LIMIT,
    ) -> list[MessageDraft]:
        statement = select(MessageDraft).where(MessageDraft.tenant_id == self._tenant_id)
        if status is not None:
            statement = statement.where(MessageDraft.status == status)
        if kind is not None:
            statement = statement.where(MessageDraft.kind == kind)
        if inquiry_id is not None:
            statement = statement.where(MessageDraft.inquiry_id == inquiry_id)
        statement = statement.order_by(
            MessageDraft.created_at.desc(), MessageDraft.id.desc()
        ).limit(max(1, min(limit, MAX_LIMIT)))
        return list(self._db.execute(statement).scalars())

    def get(self, draft_id: UUID) -> MessageDraft:
        row = (
            self._db.execute(
                select(MessageDraft).where(
                    MessageDraft.id == draft_id,
                    MessageDraft.tenant_id == self._tenant_id,
                )
            )
            .scalars()
            .first()
        )
        if row is None:
            raise DraftNotFoundError(str(draft_id))
        return row

    def edit(self, draft_id: UUID, *, body: str, actor: Actor) -> MessageDraft:
        row = self.get(draft_id)
        if not is_editable(row):
            raise DraftNotEditableError(
                f"draft {draft_id} is {row.status}"
                + (" and has an approval" if row.approval_id is not None else "")
            )
        replacement = clean_body(body)
        if replacement == row.body:
            raise DraftUnchangedError(str(draft_id))

        before = len(row.body)
        row.body = replacement
        self._db.flush()
        self._audit.record(
            self._db,
            action="inquiry.draft.edited",
            actor=actor,
            subject_type="message_draft",
            subject_id=row.id,
            after={
                "inquiry_id": str(row.inquiry_id),
                "chars_before": before,
                "chars_after": len(replacement),
            },
        )
        return row


__all__ = [
    "DEFAULT_LIMIT",
    "MAX_BODY_CHARS",
    "MAX_LIMIT",
    "DraftNotEditableError",
    "DraftNotFoundError",
    "DraftOut",
    "DraftService",
    "DraftUnchangedError",
    "DraftValidationError",
    "clean_body",
    "is_editable",
]
