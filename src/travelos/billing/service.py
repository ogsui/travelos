"""Billing ledger, gapless numbering and total verification (task 021a).

Mock-only: no invoice is issued here and no real tax/format rule is assumed.
A missing series is NEEDS_CONFIG rather than an auto-created default.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from travelos.billing.models import InvoiceSeries, LedgerEntry
from travelos.core.audit import Actor, AuditWriter
from travelos.core.db import DEFAULT_TENANT_ID
from travelos.pricing.store import PricingStore
from travelos.quotes.store import QuoteStore

if TYPE_CHECKING:
    from collections.abc import Sequence

_FY = re.compile(r"^[0-9]{4}-[0-9]{2}$")
_CURRENCY = re.compile(r"^[A-Z]{3}$")


class BillingError(Exception):
    """Base class for expected billing failures."""


class BillingConfigError(BillingError):
    """Owner config (series, format, tax table) is missing."""


class BillingTotalMismatch(BillingError):
    """Ledger totals do not match the stored price calculation."""


@dataclass(frozen=True, slots=True)
class LedgerLine:
    kind: str
    amount_paise: int
    currency: str
    source_type: str
    source_id: UUID | None = None


class BillingService:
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

    def next_number(self, *, series: str, financial_year: str) -> int:
        """Allocate the next number with a row lock; no gaps, no duplicates."""

        if not series.strip() or not _FY.fullmatch(financial_year):
            raise BillingConfigError("a non-blank series and YYYY-YY financial year are required")
        row = (
            self._db.execute(
                select(InvoiceSeries)
                .where(
                    InvoiceSeries.tenant_id == self._tenant_id,
                    InvoiceSeries.series == series,
                    InvoiceSeries.financial_year == financial_year,
                )
                .with_for_update()
            )
            .scalars()
            .first()
        )
        if row is None:
            raise BillingConfigError("NEEDS_CONFIG: no accountant-approved invoice series")
        row.last_number += 1
        self._db.flush()
        return row.last_number

    @staticmethod
    def format_number(*, series: str, financial_year: str, number: int) -> str:
        """Synthetic display form; the owner may replace it with the real rule."""

        return f"{series}/{financial_year}/{number:06d}"

    def record_ledger(
        self,
        *,
        booking_id: UUID,
        lines: Sequence[LedgerLine],
        recorded_by: UUID,
    ) -> list[LedgerEntry]:
        """Append ledger rows; nothing can ever update or delete them."""

        if not lines:
            raise BillingError("a ledger entry needs at least one line")
        entries: list[LedgerEntry] = []
        for line in lines:
            if isinstance(line.amount_paise, bool) or line.amount_paise < 0:
                raise BillingError("ledger amounts must be non-negative integer paise")
            if not _CURRENCY.fullmatch(line.currency):
                raise BillingError("ledger currency must be a 3-letter ISO code")
            if not line.source_type.strip():
                raise BillingError("ledger source_type is required")
            entry = LedgerEntry(
                tenant_id=self._tenant_id,
                booking_id=booking_id,
                kind=line.kind,
                amount_paise=line.amount_paise,
                currency=line.currency,
                source_type=line.source_type,
                source_id=line.source_id,
            )
            self._db.add(entry)
            entries.append(entry)
        self._db.flush()
        self._audit.record(
            self._db,
            action="billing.ledger_recorded",
            actor=Actor.user(recorded_by),
            subject_type="booking",
            subject_id=booking_id,
            after={
                "lines": len(entries),
                "total_paise": sum(item.amount_paise for item in entries),
            },
        )
        return entries

    def verify_totals(self, *, quote_id: UUID, lines: Sequence[LedgerLine]) -> int:
        """The invoice total must equal the stored calculation's customer price."""

        view = QuoteStore(self._db, tenant_id=self._tenant_id).load(quote_id)
        calculation = PricingStore(self._db, tenant_id=self._tenant_id).get_calculation(
            view.current.price_calculation_id
        )
        if calculation is None:
            raise BillingConfigError("the quote has no stored price calculation")
        expected = calculation.outputs.get("customer_price")
        expected_paise = expected.get("paise") if isinstance(expected, dict) else None
        if isinstance(expected_paise, bool) or not isinstance(expected_paise, int):
            raise BillingConfigError("the stored calculation has no exact customer price")
        total = sum(
            line.amount_paise for line in lines if line.kind in ("customer_receipt", "tax")
        ) - sum(line.amount_paise for line in lines if line.kind == "credit")
        if total != expected_paise:
            raise BillingTotalMismatch(
                f"ledger total {total} does not match calculation {expected_paise}"
            )
        return total


__all__ = [
    "BillingConfigError",
    "BillingError",
    "BillingService",
    "BillingTotalMismatch",
    "LedgerLine",
]
