"""Social tables (tasks 028a/028b). Tokens are never stored; message text is encrypted."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from travelos.core.db import BaseTable
from travelos.security.encryption import EncryptedString


class SocialAccount(BaseTable):
    __tablename__ = "social_accounts"

    platform: Mapped[str] = mapped_column(String(20), nullable=False)
    account_ref: Mapped[str] = mapped_column(String(200), nullable=False)
    token_ref: Mapped[str] = mapped_column(String(200), nullable=False)
    token_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_by: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))


class ScheduledPost(BaseTable):
    __tablename__ = "scheduled_posts"

    draft_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    account_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="queued")
    idempotency_key: Mapped[str] = mapped_column(String(200), nullable=False)
    publish_ref: Mapped[str | None] = mapped_column(String(200))
    created_by: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))


class SocialMetricSample(BaseTable):
    """One idempotent account/post metric reading (task 028b)."""

    __tablename__ = "social_metric_samples"

    account_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("social_accounts.id", ondelete="CASCADE"),
        nullable=False,
    )
    scheduled_post_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("scheduled_posts.id", ondelete="SET NULL")
    )
    metric: Mapped[str] = mapped_column(String(40), nullable=False)
    value: Mapped[int] = mapped_column(BigInteger, nullable=False)
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    source: Mapped[str] = mapped_column(String(40), nullable=False, default="mock")
    idempotency_key: Mapped[str] = mapped_column(String(200), nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "account_id", "idempotency_key", name="uq_social_metric_samples_key"
        ),
        CheckConstraint("value >= 0", name="ck_social_metric_samples_value"),
        Index("ix_social_metric_samples_account", "tenant_id", "account_id", "captured_at"),
    )


class SocialInboxItem(BaseTable):
    """A triaged comment or DM. Body is untrusted customer text, encrypted at rest."""

    __tablename__ = "social_inbox_items"

    account_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("social_accounts.id", ondelete="CASCADE"),
        nullable=False,
    )
    external_ref: Mapped[str] = mapped_column(String(200), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    body: Mapped[str] = mapped_column(EncryptedString(), nullable=False)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="triaged")
    category: Mapped[str | None] = mapped_column(String(20))
    created_by: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))

    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "account_id", "external_ref", name="uq_social_inbox_items_ref"
        ),
        CheckConstraint("kind IN ('comment', 'direct_message')", name="ck_social_inbox_items_kind"),
        CheckConstraint(
            "status IN ('new', 'triaged', 'replied', 'ignored')",
            name="ck_social_inbox_items_status",
        ),
        CheckConstraint(
            "category IS NULL OR category IN ('thanks', 'faq', 'complaint', 'other')",
            name="ck_social_inbox_items_category",
        ),
        Index("ix_social_inbox_items_status", "tenant_id", "status"),
    )


class SocialReply(BaseTable):
    """An approval-gated reply draft. Nothing is sent from this module."""

    __tablename__ = "social_replies"

    inbox_item_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("social_inbox_items.id", ondelete="CASCADE"),
        nullable=False,
    )
    account_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("social_accounts.id", ondelete="CASCADE"),
        nullable=False,
    )
    body: Mapped[str] = mapped_column(EncryptedString(), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending_approval")
    approval_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("approval_requests.id", ondelete="SET NULL")
    )
    created_by: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending_approval', 'approved', 'rejected')",
            name="ck_social_replies_status",
        ),
        Index("ix_social_replies_item", "tenant_id", "inbox_item_id"),
    )


__all__ = [
    "ScheduledPost",
    "SocialAccount",
    "SocialInboxItem",
    "SocialMetricSample",
    "SocialReply",
]
