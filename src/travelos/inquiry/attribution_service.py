"""Persist lead attribution and link it to a public-form inquiry."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from travelos.channels.service import InboundResult
from travelos.core.audit import Actor, AuditWriter
from travelos.core.db import DEFAULT_TENANT_ID
from travelos.inquiry.attribution import LeadAttribution
from travelos.inquiry.models import Inquiry
from travelos.inquiry.models import LeadAttribution as LeadAttributionRow
from travelos.inquiry.service import InquiryService


@dataclass(frozen=True, slots=True)
class WebFormInquiryLink:
    """The inquiry and attribution row created for a fresh web-form submission."""

    inquiry: Inquiry | None
    attribution: LeadAttributionRow | None


class LeadAttributionService:
    def __init__(self, audit: AuditWriter | None = None) -> None:
        self._audit = audit or AuditWriter()

    def record(
        self,
        db: Session,
        *,
        inquiry_id: UUID,
        attribution: LeadAttribution,
        tenant_id: UUID = DEFAULT_TENANT_ID,
    ) -> LeadAttributionRow:
        """Store one attribution row per lead; replays never append another."""

        existing = db.execute(
            select(LeadAttributionRow).where(
                LeadAttributionRow.tenant_id == tenant_id,
                LeadAttributionRow.inquiry_id == inquiry_id,
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing

        row = LeadAttributionRow(
            tenant_id=tenant_id,
            inquiry_id=inquiry_id,
            **attribution.as_dict(),
        )
        db.add(row)
        db.flush()
        self._audit.record(
            db,
            action="lead.attribution_recorded",
            actor=Actor.system(),
            subject_type="inquiry",
            subject_id=inquiry_id,
            after={"inquiry_id": str(inquiry_id), **attribution.as_dict()},
        )
        return row


def link_web_form_submission(
    db: Session,
    *,
    result: InboundResult,
    attribution: LeadAttribution,
    audit: AuditWriter | None = None,
    tenant_id: UUID = DEFAULT_TENANT_ID,
) -> WebFormInquiryLink:
    """Create the inquiry for a new form message, then attach its attribution.

    A duplicate submission already has its conversation and must not create a
    second inquiry or overwrite attribution supplied on the first submission.
    """

    if result.duplicate:
        return WebFormInquiryLink(inquiry=None, attribution=None)

    existing = db.execute(
        select(Inquiry).where(
            Inquiry.tenant_id == tenant_id,
            Inquiry.conversation_id == result.conversation.id,
        )
    ).scalar_one_or_none()
    if existing is not None:
        row = db.execute(
            select(LeadAttributionRow).where(
                LeadAttributionRow.tenant_id == tenant_id,
                LeadAttributionRow.inquiry_id == existing.id,
            )
        ).scalar_one_or_none()
        return WebFormInquiryLink(inquiry=existing, attribution=row)

    inquiry = InquiryService(audit=audit).create(
        db,
        conversation_id=result.conversation.id,
        tenant_id=tenant_id,
    )
    row = LeadAttributionService(audit=audit).record(
        db,
        inquiry_id=inquiry.id,
        attribution=attribution,
        tenant_id=tenant_id,
    )
    return WebFormInquiryLink(inquiry=inquiry, attribution=row)
