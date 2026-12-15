"""Content ideas, price verification and approval-gated drafts (task 027a).

No LLM invents a price, offer, licence or brand claim here. A price claim must
cite a live supplier snapshot; an asset must carry a licence. Drafts go through
the existing approval matrix and are never published by this module.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from travelos.approval.service import ApprovalService
from travelos.core.audit import Actor, AuditWriter
from travelos.core.db import DEFAULT_TENANT_ID
from travelos.marketing.models import ContentAsset, ContentDraft, ContentIdea
from travelos.suppliers.records import PriceSnapshot

_SOURCES = frozenset({"offer", "festival", "seasonality"})
_CHANNELS = frozenset(
    {"whatsapp", "email", "sms", "instagram", "facebook", "google_business", "web_form"}
)


class ContentError(Exception):
    """Base class for expected content failures."""


class PriceUnverifiableError(ContentError):
    """A price/offer cannot be proven from an unexpired snapshot."""


class ContentConfigError(ContentError):
    """Brand or asset configuration is missing; fail closed."""


@dataclass(frozen=True, slots=True)
class PriceVerification:
    verified: bool
    reason: str
    total_paise: int | None = None
    currency: str | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "verified": self.verified,
            "reason": self.reason,
            "total_paise": self.total_paise,
            "currency": self.currency,
        }


class ContentService:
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

    def create_idea(
        self,
        *,
        source_type: str,
        source_ref: str,
        title: str,
        proposed_date: date | None = None,
        created_by: UUID,
    ) -> ContentIdea:
        if source_type not in _SOURCES or not source_ref.strip() or not title.strip():
            raise ContentError("an idea needs a known source, reference and title")
        row = ContentIdea(
            tenant_id=self._tenant_id,
            source_type=source_type,
            source_ref=source_ref.strip(),
            title=title.strip()[:200],
            proposed_date=proposed_date,
            status="new",
            created_by=created_by,
        )
        self._db.add(row)
        self._db.flush()
        return row

    def register_asset(
        self,
        *,
        ref: str,
        source: str,
        licence: str,
        created_by: UUID,
        licence_expires_at: date | None = None,
        ai_generated: bool = False,
    ) -> ContentAsset:
        if not ref.strip() or not source.strip() or not licence.strip():
            raise ContentError("an asset needs a reference, source and licence")
        row = ContentAsset(
            tenant_id=self._tenant_id,
            ref=ref.strip(),
            source=source.strip(),
            licence=licence.strip(),
            licence_expires_at=licence_expires_at,
            ai_generated=ai_generated,
            created_by=created_by,
        )
        self._db.add(row)
        self._db.flush()
        self._audit.record(
            self._db,
            action="content.asset_registered",
            actor=Actor.user(created_by),
            subject_type="content_asset",
            subject_id=row.id,
            after={"source": source.strip(), "ai_generated": ai_generated},
        )
        return row

    def verify_price(
        self, snapshot_id: UUID, claimed_paise: int, claimed_currency: str, *, now: datetime
    ) -> PriceVerification:
        """The only way a price claim becomes publishable."""

        snapshot = (
            self._db.execute(
                select(PriceSnapshot).where(
                    PriceSnapshot.id == snapshot_id,
                    PriceSnapshot.tenant_id == self._tenant_id,
                )
            )
            .scalars()
            .first()
        )
        if snapshot is None:
            return PriceVerification(False, "snapshot_not_found")
        if snapshot.expires_at <= now:
            return PriceVerification(False, "snapshot_expired")
        total = snapshot.net_paise + snapshot.taxes_paise
        if claimed_paise != total or claimed_currency != snapshot.currency:
            return PriceVerification(False, "claim_mismatch", total, snapshot.currency)
        return PriceVerification(True, "verified", total, snapshot.currency)

    def create_draft(
        self,
        *,
        idea_id: UUID,
        channel: str,
        body: str,
        created_by: UUID,
        asset_id: UUID | None = None,
        price_claim_paise: int | None = None,
        price_snapshot_id: UUID | None = None,
        currency: str = "INR",
        now: datetime | None = None,
    ) -> ContentDraft:
        """Create an approval-gated draft; block unverifiable prices."""

        if channel not in _CHANNELS or not body.strip():
            raise ContentError("a draft needs a supported channel and body")
        idea = (
            self._db.execute(
                select(ContentIdea).where(
                    ContentIdea.id == idea_id, ContentIdea.tenant_id == self._tenant_id
                )
            )
            .scalars()
            .first()
        )
        if idea is None:
            raise ContentError("idea_not_found")
        instant = now or datetime.now(UTC)
        verification: PriceVerification | None = None
        if price_claim_paise is not None:
            if price_snapshot_id is None:
                raise PriceUnverifiableError("price_claim_without_snapshot")
            verification = self.verify_price(
                price_snapshot_id, price_claim_paise, currency, now=instant
            )
            if not verification.verified:
                raise PriceUnverifiableError(verification.reason)
        if asset_id is not None:
            asset = (
                self._db.execute(
                    select(ContentAsset).where(
                        ContentAsset.id == asset_id,
                        ContentAsset.tenant_id == self._tenant_id,
                    )
                )
                .scalars()
                .first()
            )
            if asset is None:
                raise ContentError("asset_not_found")
            if asset.licence_expires_at and asset.licence_expires_at < instant.date():
                raise ContentConfigError("asset licence has expired")

        action = "social.post_priced" if verification else "social.post_evergreen"
        submission = self._approvals.submit(
            self._db,
            action_type=action,
            subject_type="content_idea",
            subject_id=idea_id,
            proposed={
                "idea_id": str(idea_id),
                "channel": channel,
                "price_verified": verification.verified if verification else False,
                "asset_id": str(asset_id) if asset_id else None,
            },
            requested_by=created_by,
            value_paise=0,
            tenant_id=self._tenant_id,
        )
        row = ContentDraft(
            tenant_id=self._tenant_id,
            idea_id=idea_id,
            channel=channel,
            body=body.strip(),
            asset_id=asset_id,
            price_snapshot_id=price_snapshot_id,
            price_claim_paise=price_claim_paise,
            price_claim_currency=currency if price_claim_paise is not None else None,
            status="pending_approval",
            approval_id=submission.approval.id if submission.approval else None,
            created_by=created_by,
        )
        self._db.add(row)
        self._db.flush()
        self._audit.record(
            self._db,
            action="content.draft_created",
            actor=Actor.user(created_by),
            subject_type="content_draft",
            subject_id=row.id,
            after={
                "action_type": action,
                "price_verified": verification.verified if verification else False,
            },
        )
        return row

    def create_variant_drafts(
        self,
        source_draft_id: UUID,
        *,
        variants: Sequence[str],
        created_by: UUID,
        now: datetime | None = None,
    ) -> tuple[ContentDraft, ...]:
        """Store human-written variants; each one gets its own approval gate."""

        source = (
            self._db.execute(
                select(ContentDraft).where(
                    ContentDraft.id == source_draft_id,
                    ContentDraft.tenant_id == self._tenant_id,
                )
            )
            .scalars()
            .first()
        )
        if source is None:
            raise ContentError("draft_not_found")
        if not variants or any(not body.strip() for body in variants):
            raise ContentError("variants must be non-empty human-written text")
        created = []
        for body in variants:
            created.append(
                self.create_draft(
                    idea_id=source.idea_id,
                    channel=source.channel,
                    body=body,
                    created_by=created_by,
                    asset_id=source.asset_id,
                    price_claim_paise=source.price_claim_paise,
                    price_snapshot_id=source.price_snapshot_id,
                    now=now,
                )
            )
        return tuple(created)


__all__ = [
    "ContentConfigError",
    "ContentError",
    "ContentService",
    "PriceUnverifiableError",
    "PriceVerification",
]
