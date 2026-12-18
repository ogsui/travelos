"""Idempotent accounting export records."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from travelos.core.db import BaseTable

_KINDS = "'invoice_update', 'monthly_pack', 'tally', 'zoho', 'reconciliation'"


class AccountingExport(BaseTable):
    __tablename__ = "accounting_exports"

    kind: Mapped[str] = mapped_column(String(30), nullable=False)
    subject_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))
    idempotency_key: Mapped[str] = mapped_column(String(200), nullable=False)
    external_ref: Mapped[str] = mapped_column(String(300), nullable=False)
    row_count: Mapped[int] = mapped_column(Integer, nullable=False)
    created_by: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )

    __table_args__ = (
        CheckConstraint(f"kind IN ({_KINDS})", name="ck_accounting_exports_kind"),
        CheckConstraint("row_count >= 0", name="ck_accounting_exports_row_count"),
        UniqueConstraint("tenant_id", "kind", "idempotency_key", name="uq_accounting_exports_key"),
    )


__all__ = ["AccountingExport"]
