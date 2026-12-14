"""Document consistency and customer portal links (task 022a).

Only a token hash is stored. A bundle with a mismatch cannot be exposed; links
expire and can be revoked. No document is sent to a customer here.
"""

from __future__ import annotations

import hashlib
import secrets
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from travelos.approval.service import ApprovalService
from travelos.booking.models import Booking
from travelos.core.audit import Actor, AuditWriter
from travelos.core.db import DEFAULT_TENANT_ID
from travelos.core.models import HumanTask
from travelos.documents.models import DocumentBundle, DocumentDelivery, PortalLink, TravelDocument
from travelos.documents.render import bundle_html
from travelos.quotes.pdf import render_pdf

if TYPE_CHECKING:
    from collections.abc import Sequence


class DocumentError(Exception):
    """Base class for expected document failures."""


class DocumentNotFoundError(DocumentError):
    pass


class DocumentMismatchError(DocumentError):
    """The bundle has inconsistencies and must not be exposed."""


class PortalLinkError(DocumentError):
    """The link is unknown, expired or revoked."""


@dataclass(frozen=True, slots=True)
class ConsistencyReport:
    bundle_id: UUID
    codes: tuple[str, ...]

    @property
    def passed(self) -> bool:
        return not self.codes

    def to_dict(self) -> dict[str, object]:
        return {"bundle_id": str(self.bundle_id), "passed": self.passed, "codes": list(self.codes)}


@dataclass(frozen=True, slots=True)
class PortalView:
    bundle_id: UUID
    status: str
    documents: tuple[dict[str, object], ...]

    def to_dict(self) -> dict[str, object]:
        return {
            "bundle_id": str(self.bundle_id),
            "status": self.status,
            "documents": list(self.documents),
        }


@dataclass(frozen=True, slots=True)
class IssuedLink:
    token: str
    link_id: UUID
    expires_at: datetime


class DocumentService:
    def __init__(
        self,
        db: Session,
        *,
        tenant_id: UUID = DEFAULT_TENANT_ID,
        audit: AuditWriter | None = None,
        approvals: ApprovalService | None = None,
    ) -> None:
        self._db = db
        self._tenant_id = tenant_id
        self._audit = audit or AuditWriter()
        self._approvals = approvals or ApprovalService()

    def bundle(self, bundle_id: UUID) -> DocumentBundle:
        row = (
            self._db.execute(
                select(DocumentBundle).where(
                    DocumentBundle.id == bundle_id,
                    DocumentBundle.tenant_id == self._tenant_id,
                )
            )
            .scalars()
            .first()
        )
        if row is None:
            raise DocumentNotFoundError(str(bundle_id))
        return row

    def create_bundle(
        self,
        *,
        booking_id: UUID,
        documents: Sequence[tuple[str, str, dict[str, object]]],
        created_by: UUID,
    ) -> DocumentBundle:
        booking = (
            self._db.execute(
                select(Booking).where(
                    Booking.id == booking_id, Booking.tenant_id == self._tenant_id
                )
            )
            .scalars()
            .first()
        )
        if booking is None:
            raise DocumentNotFoundError(str(booking_id))
        if not documents:
            raise DocumentError("a bundle needs at least one document")
        row = DocumentBundle(tenant_id=self._tenant_id, booking_id=booking_id, status="draft")
        self._db.add(row)
        self._db.flush()
        for kind, reference, data in documents:
            if not reference.strip():
                raise DocumentError("document references must not be blank")
            self._db.add(
                TravelDocument(
                    tenant_id=self._tenant_id,
                    bundle_id=row.id,
                    kind=kind,
                    reference=reference,
                    data=dict(data),
                )
            )
        self._db.flush()
        self._audit.record(
            self._db,
            action="documents.bundle_created",
            actor=Actor.user(created_by),
            subject_type="document_bundle",
            subject_id=row.id,
            after={"booking_id": str(booking_id), "documents": len(documents)},
        )
        return row

    def documents(self, bundle_id: UUID) -> tuple[TravelDocument, ...]:
        return tuple(
            self._db.execute(
                select(TravelDocument)
                .where(
                    TravelDocument.tenant_id == self._tenant_id,
                    TravelDocument.bundle_id == bundle_id,
                )
                .order_by(TravelDocument.created_at, TravelDocument.id)
            ).scalars()
        )

    def check(self, bundle_id: UUID, *, now: datetime | None = None) -> ConsistencyReport:
        """Compare all stored document facts and the booking, by code only."""

        row = self.bundle(bundle_id)
        docs = self.documents(bundle_id)
        booking = (
            self._db.execute(
                select(Booking).where(
                    Booking.id == row.booking_id, Booking.tenant_id == self._tenant_id
                )
            )
            .scalars()
            .first()
        )
        if booking is None:
            raise DocumentNotFoundError(str(row.booking_id))

        def values(field: str) -> set[str]:
            found: set[str] = set()
            for doc in docs:
                value = doc.data.get(field)
                if value is None:
                    continue
                if isinstance(value, list):
                    found.update(str(item) for item in value)
                else:
                    found.add(str(value))
            return found

        codes: list[str] = []
        for field in ("traveller_names", "pnr", "start_date", "end_date", "currency"):
            if len(values(field)) > 1:
                codes.append(f"mismatch:{field}")
        amounts = {
            doc.data["amount_paise"]
            for doc in docs
            if isinstance(doc.data.get("amount_paise"), int)
        }
        if any(amount != booking.total_paise for amount in amounts):
            codes.append("mismatch:amount_paise")
        if amounts and len(amounts) > 1:
            codes.append("mismatch:amount_paise")

        report = ConsistencyReport(bundle_id=bundle_id, codes=tuple(sorted(set(codes))))
        row.status = "needs_human" if not report.passed else "checked"
        row.checked_at = now or datetime.now(UTC)
        self._db.flush()
        if (
            not report.passed
            and self._db.execute(
                select(HumanTask.id).where(
                    HumanTask.tenant_id == self._tenant_id,
                    HumanTask.task_type == "documents.mismatch",
                    HumanTask.subject_id == bundle_id,
                    HumanTask.status.in_(("open", "in_progress")),
                )
            )
            .scalars()
            .first()
            is None
        ):
            self._db.add(
                HumanTask(
                    tenant_id=self._tenant_id,
                    task_type="documents.mismatch",
                    subject_type="document_bundle",
                    subject_id=bundle_id,
                    title=f"Document mismatch needs review: {bundle_id}",
                    assignee_role="agent",
                    priority="high",
                    status="open",
                )
            )
            self._db.flush()
        self._audit.record(
            self._db,
            action="documents.consistency_checked",
            actor=Actor.system(),
            subject_type="document_bundle",
            subject_id=bundle_id,
            after={"passed": report.passed, "code_count": len(report.codes)},
        )
        return report

    def issue_link(
        self,
        bundle_id: UUID,
        *,
        created_by: UUID,
        ttl_minutes: int = 720,
        now: datetime | None = None,
    ) -> IssuedLink:
        row = self.bundle(bundle_id)
        if row.status != "checked":
            raise DocumentMismatchError("a bundle must pass its consistency check before issue")
        if ttl_minutes < 1 or ttl_minutes > 43_200:
            raise DocumentError("link ttl must be 1-43200 minutes")
        instant = now or datetime.now(UTC)
        token = secrets.token_urlsafe(32)
        link = PortalLink(
            tenant_id=self._tenant_id,
            bundle_id=bundle_id,
            token_hash=hashlib.sha256(token.encode()).hexdigest(),
            expires_at=instant + timedelta(minutes=ttl_minutes),
            created_by=created_by,
        )
        self._db.add(link)
        self._db.flush()
        self._audit.record(
            self._db,
            action="documents.portal_link_issued",
            actor=Actor.user(created_by),
            subject_type="document_bundle",
            subject_id=bundle_id,
            after={"expires_at": link.expires_at.isoformat(), "link_id": str(link.id)},
        )
        return IssuedLink(token=token, link_id=link.id, expires_at=link.expires_at)

    def revoke_link(
        self, link_id: UUID, *, actor_id: UUID, now: datetime | None = None
    ) -> PortalLink:
        link = (
            self._db.execute(
                select(PortalLink).where(
                    PortalLink.id == link_id, PortalLink.tenant_id == self._tenant_id
                )
            )
            .scalars()
            .first()
        )
        if link is None:
            raise DocumentNotFoundError(str(link_id))
        link.revoked_at = now or datetime.now(UTC)
        self._db.flush()
        self._audit.record(
            self._db,
            action="documents.portal_link_revoked",
            actor=Actor.user(actor_id),
            subject_type="document_bundle",
            subject_id=link.bundle_id,
            after={"link_id": str(link_id)},
        )
        return link

    def read_portal(self, token: str, *, now: datetime | None = None) -> PortalView:
        digest = hashlib.sha256(token.encode()).hexdigest()
        link = (
            self._db.execute(
                select(PortalLink).where(
                    PortalLink.tenant_id == self._tenant_id, PortalLink.token_hash == digest
                )
            )
            .scalars()
            .first()
        )
        instant = now or datetime.now(UTC)
        if link is None or link.revoked_at is not None or link.expires_at <= instant:
            raise PortalLinkError("portal link is unavailable")
        link.last_used_at = instant
        row = self.bundle(link.bundle_id)
        docs = self.documents(row.id)
        return PortalView(
            bundle_id=row.id,
            status=row.status,
            documents=tuple(
                {"kind": doc.kind, "reference": doc.reference, "data": doc.data} for doc in docs
            ),
        )

    def render_bundle(
        self,
        bundle_id: UUID,
        *,
        renderer: Callable[[str], bytes] = render_pdf,
        weather: str | None = None,
        fx: str | None = None,
        visa_source_verified: bool = False,
        visa_text: str | None = None,
    ) -> bytes:
        """Render a checked bundle; no visa/weather/FX data is fabricated."""

        row = self.bundle(bundle_id)
        if row.status not in ("checked", "issued"):
            raise DocumentMismatchError("only a checked bundle can be rendered")
        return renderer(
            bundle_html(
                row,
                self.documents(bundle_id),
                weather=weather,
                fx=fx,
                visa_source_verified=visa_source_verified,
                visa_text=visa_text,
            )
        )

    def request_delivery(
        self, bundle_id: UUID, *, channel: str, requested_by: UUID
    ) -> DocumentDelivery:
        """Open a documents.send approval; never send or mark as sent."""

        row = self.bundle(bundle_id)
        if row.status != "checked":
            raise DocumentMismatchError("a bundle must pass its consistency check before delivery")
        if channel not in ("whatsapp", "email", "sms", "phone", "web_form"):
            raise DocumentError("unsupported delivery channel")
        submission = self._approvals.submit(
            self._db,
            action_type="documents.send",
            subject_type="document_bundle",
            subject_id=row.id,
            proposed={
                "bundle_id": str(row.id),
                "channel": channel,
                "document_count": len(self.documents(bundle_id)),
            },
            requested_by=requested_by,
            value_paise=0,
            tenant_id=self._tenant_id,
        )
        delivery = DocumentDelivery(
            tenant_id=self._tenant_id,
            bundle_id=row.id,
            channel=channel,
            approval_id=submission.approval.id if submission.approval else None,
            status="pending_approval",
            requested_by=requested_by,
        )
        self._db.add(delivery)
        self._db.flush()
        self._audit.record(
            self._db,
            action="documents.delivery_requested",
            actor=Actor.user(requested_by),
            subject_type="document_bundle",
            subject_id=row.id,
            after={
                "channel": channel,
                "approval_id": str(delivery.approval_id) if delivery.approval_id else None,
            },
        )
        return delivery


__all__ = [
    "ConsistencyReport",
    "DocumentError",
    "DocumentMismatchError",
    "DocumentNotFoundError",
    "DocumentService",
    "IssuedLink",
    "PortalLinkError",
    "PortalView",
]
