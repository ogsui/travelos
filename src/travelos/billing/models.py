"""Billing tables (task 021a). Ledger rows are append-only in ORM and database."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from uuid import UUID

from sqlalchemy import CHAR, BigInteger, DateTime, Integer, String, event, inspect
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from travelos.core.db import BaseTable
from travelos.core.errors import AppendOnlyError


class LedgerKind(StrEnum):
    CUSTOMER_RECEIPT = "customer_receipt"
    SUPPLIER_COST = "supplier_cost"
    MARGIN = "margin"
    TAX = "tax"
    CREDIT = "credit"


class InvoiceSeries(BaseTable):
    __tablename__ = "invoice_series"

    series: Mapped[str] = mapped_column(String(40), nullable=False)
    financial_year: Mapped[str] = mapped_column(String(7), nullable=False)
    last_number: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class Invoice(BaseTable):
    __tablename__ = "invoices"

    booking_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    series: Mapped[str] = mapped_column(String(40), nullable=False)
    financial_year: Mapped[str] = mapped_column(String(7), nullable=False)
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft")
    total_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(CHAR(3), nullable=False)
    lines: Mapped[list[dict[str, object]]] = mapped_column(JSONB, nullable=False)
    pdf_ref: Mapped[str | None] = mapped_column(String(500))
    issued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    accountant_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))
    void_reason: Mapped[str | None] = mapped_column(String(80))
    source_calculation_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))


def _block_issued_update(mapper: object, connection: object, target: Invoice) -> None:
    del mapper, connection
    history = inspect(target).attrs.status.history
    old = history.deleted[0] if history.deleted else None
    new = history.added[0] if history.added else target.status
    if old in ("issued", "void") and not (old == "issued" and new == "void"):
        raise AppendOnlyError("issued invoices are immutable: UPDATE is forbidden")


def _block_issued_delete(mapper: object, connection: object, target: Invoice) -> None:
    del mapper, connection
    if target.status in ("issued", "void"):
        raise AppendOnlyError("issued invoices are immutable: DELETE is forbidden")


event.listen(Invoice, "before_update", _block_issued_update)
event.listen(Invoice, "before_delete", _block_issued_delete)


class LedgerEntry(BaseTable):
    __tablename__ = "ledger_entries"

    booking_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    amount_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(CHAR(3), nullable=False)
    source_type: Mapped[str] = mapped_column(String(40), nullable=False)
    source_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))


def _block_update(mapper: object, connection: object, target: object) -> None:
    del mapper, connection, target
    raise AppendOnlyError("ledger entries are append-only: UPDATE is forbidden")


def _block_delete(mapper: object, connection: object, target: object) -> None:
    del mapper, connection, target
    raise AppendOnlyError("ledger entries are append-only: DELETE is forbidden")


event.listen(LedgerEntry, "before_update", _block_update)
event.listen(LedgerEntry, "before_delete", _block_delete)

__all__ = ["Invoice", "InvoiceSeries", "LedgerEntry", "LedgerKind"]
