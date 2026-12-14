"""Travel document bundle and portal-link tables (task 022a)."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import CHAR, DateTime, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from travelos.core.db import BaseTable


class DocumentBundle(BaseTable):
    __tablename__ = "travel_document_bundles"

    booking_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft")
    checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TravelDocument(BaseTable):
    __tablename__ = "travel_documents"

    bundle_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    reference: Mapped[str] = mapped_column(String(200), nullable=False)
    data: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)


class DocumentDelivery(BaseTable):
    __tablename__ = "document_deliveries"

    bundle_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    channel: Mapped[str] = mapped_column(String(20), nullable=False)
    approval_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending_approval")
    requested_by: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))


class PortalLink(BaseTable):
    __tablename__ = "portal_links"

    bundle_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    token_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))


__all__ = ["DocumentBundle", "DocumentDelivery", "PortalLink", "TravelDocument"]
