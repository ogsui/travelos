"""Marketing content tables (task 027a). No draft is published from this module."""

from __future__ import annotations

from datetime import date
from uuid import UUID

from sqlalchemy import CHAR, BigInteger, Boolean, Date, String, Text
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from travelos.core.db import BaseTable


class ContentIdea(BaseTable):
    __tablename__ = "content_ideas"

    source_type: Mapped[str] = mapped_column(String(20), nullable=False)
    source_ref: Mapped[str] = mapped_column(String(200), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    proposed_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="new")
    created_by: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))


class ContentAsset(BaseTable):
    __tablename__ = "content_assets"

    ref: Mapped[str] = mapped_column(String(500), nullable=False)
    source: Mapped[str] = mapped_column(String(200), nullable=False)
    licence: Mapped[str] = mapped_column(String(200), nullable=False)
    licence_expires_at: Mapped[date | None] = mapped_column(Date)
    ai_generated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_by: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))


class ContentDraft(BaseTable):
    __tablename__ = "content_drafts"

    idea_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    channel: Mapped[str] = mapped_column(String(20), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    asset_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))
    price_snapshot_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))
    price_claim_paise: Mapped[int | None] = mapped_column(BigInteger)
    price_claim_currency: Mapped[str | None] = mapped_column(CHAR(3))
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft")
    approval_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))
    created_by: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))


__all__ = ["ContentAsset", "ContentDraft", "ContentIdea"]
