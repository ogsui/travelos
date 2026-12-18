"""Idempotent export records and deterministic reconciliation totals."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from travelos.accounting.adapters import WorkbookPort
from travelos.accounting.models import AccountingExport
from travelos.billing.models import Invoice
from travelos.booking.models import SupplierPayment
from travelos.core.audit import Actor, AuditWriter
from travelos.core.db import DEFAULT_TENANT_ID
from travelos.payments.models import PaymentEvent, PaymentLink, PaymentSchedule

_PERIOD_KINDS = frozenset({"monthly_pack", "tally", "zoho"})


class AccountingError(RuntimeError):
    """Base class for expected accounting failures."""


class AccountingService:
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

    def _period(self, period: str) -> tuple[datetime, datetime]:
        try:
            start = datetime.strptime(period, "%Y-%m").replace(tzinfo=UTC)
        except ValueError as exc:
            raise AccountingError("period must be YYYY-MM") from exc
        end = (start.replace(day=28) + timedelta(days=4)).replace(day=1)
        return start, end

    def _record(
        self,
        *,
        kind: str,
        subject_id: UUID | None,
        idempotency_key: str,
        rows: Sequence[Mapping[str, object]],
        exporter: WorkbookPort,
        created_by: UUID,
    ) -> AccountingExport:
        existing = self._db.execute(
            select(AccountingExport).where(
                AccountingExport.tenant_id == self._tenant_id,
                AccountingExport.kind == kind,
                AccountingExport.idempotency_key == idempotency_key,
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing
        external_ref = exporter.write(kind, idempotency_key, rows)
        row = AccountingExport(
            tenant_id=self._tenant_id,
            kind=kind,
            subject_id=subject_id,
            idempotency_key=idempotency_key,
            external_ref=external_ref,
            row_count=len(rows),
            created_by=created_by,
        )
        self._db.add(row)
        self._db.flush()
        self._audit.record(
            self._db,
            action="accounting.export_written",
            actor=Actor.user(created_by),
            subject_type="accounting_export",
            subject_id=row.id,
            after={"kind": kind, "row_count": len(rows)},
        )
        self._db.flush()
        return row

    def export_invoice(
        self, invoice_id: UUID, *, exporter: WorkbookPort, created_by: UUID
    ) -> AccountingExport:
        invoice = self._db.execute(
            select(Invoice).where(Invoice.id == invoice_id, Invoice.tenant_id == self._tenant_id)
        ).scalar_one_or_none()
        if invoice is None or invoice.status != "issued":
            raise AccountingError("only an issued invoice can be exported")
        rows: list[Mapping[str, object]] = [
            {
                "series": invoice.series,
                "number": invoice.number,
                "kind": invoice.kind,
                "total_paise": invoice.total_paise,
                "currency": invoice.currency,
                "issued_at": invoice.issued_at.isoformat() if invoice.issued_at else None,
            }
        ]
        return self._record(
            kind="invoice_update",
            subject_id=invoice.id,
            idempotency_key=f"invoice:{invoice.id}",
            rows=rows,
            exporter=exporter,
            created_by=created_by,
        )

    def export_period(
        self, kind: str, period: str, *, exporter: WorkbookPort, created_by: UUID
    ) -> AccountingExport:
        if kind not in _PERIOD_KINDS:
            raise AccountingError("unknown period export kind")
        start, end = self._period(period)
        invoices = self._db.execute(
            select(Invoice).where(
                Invoice.tenant_id == self._tenant_id,
                Invoice.status == "issued",
                Invoice.issued_at >= start,
                Invoice.issued_at < end,
            )
        ).scalars()
        rows: list[Mapping[str, object]] = [
            {
                "series": invoice.series,
                "number": invoice.number,
                "kind": invoice.kind,
                "total_paise": invoice.total_paise,
                "currency": invoice.currency,
            }
            for invoice in invoices
        ]
        return self._record(
            kind=kind,
            subject_id=None,
            idempotency_key=f"{kind}:{period}",
            rows=rows,
            exporter=exporter,
            created_by=created_by,
        )

    def reconciliation(
        self, period: str, *, exporter: WorkbookPort, created_by: UUID
    ) -> AccountingExport:
        """Side-by-side totals by currency; no invented per-record matching."""

        start, end = self._period(period)
        customer: dict[str, int] = defaultdict(int)
        seen_links: set[UUID] = set()
        for event in self._db.execute(
            select(PaymentEvent).where(
                PaymentEvent.tenant_id == self._tenant_id,
                PaymentEvent.decision == "applied",
                PaymentEvent.occurred_at >= start,
                PaymentEvent.occurred_at < end,
            )
        ).scalars():
            link = self._db.get(PaymentLink, event.link_id)
            if link is None or link.id in seen_links or link.status != "paid":
                continue
            schedule = self._db.get(PaymentSchedule, link.schedule_id)
            if schedule is None:
                continue
            seen_links.add(link.id)
            customer[schedule.currency] += schedule.total_paise

        supplier: dict[str, int] = defaultdict(int)
        for payment in self._db.execute(
            select(SupplierPayment).where(
                SupplierPayment.tenant_id == self._tenant_id,
                SupplierPayment.created_at >= start,
                SupplierPayment.created_at < end,
            )
        ).scalars():
            supplier[payment.currency] += payment.amount_paise

        rows: list[Mapping[str, object]] = []
        for currency in sorted(set(customer) | set(supplier)):
            rows.append(
                {
                    "currency": currency,
                    "customer_paise": customer[currency],
                    "supplier_paise": supplier[currency],
                    "difference_paise": customer[currency] - supplier[currency],
                }
            )
        return self._record(
            kind="reconciliation",
            subject_id=None,
            idempotency_key=f"reconciliation:{period}",
            rows=rows,
            exporter=exporter,
            created_by=created_by,
        )


__all__ = ["AccountingError", "AccountingService"]
