"""Integration tests for price-verified, approval-gated content (task 027a).

All offers, licences and prices are synthetic. Nothing is published.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest
from quote_fixtures import make_user
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from travelos.core.db import DEFAULT_TENANT_ID
from travelos.marketing.service import (
    ContentConfigError,
    ContentError,
    ContentService,
    PriceUnverifiableError,
)
from travelos.suppliers.records import PriceSnapshot, Supplier

NOW = datetime(2026, 12, 20, 9, 0, tzinfo=UTC)


def seed_snapshot(db: Session, *, expires_at: datetime) -> PriceSnapshot:
    supplier = Supplier(
        tenant_id=DEFAULT_TENANT_ID,
        name=f"Synthetic Supplier {uuid4().hex[:6]}",
        adapter="simulator",
    )
    db.add(supplier)
    db.flush()
    row = PriceSnapshot(
        tenant_id=DEFAULT_TENANT_ID,
        supplier_id=supplier.id,
        offer_id=f"offer-{uuid4().hex[:8]}",
        product_type="flight",
        payload={"offer_id": "synthetic"},
        net_paise=100_000,
        taxes_paise=5_000,
        currency="INR",
        fare_rules={},
        fetched_at=NOW - timedelta(hours=1),
        expires_at=expires_at,
        request_hash="a" * 64,
    )
    db.add(row)
    db.flush()
    return row


def test_evergreen_draft_is_approval_gated_and_assets_carry_licences(db: Session) -> None:
    creator = make_user(db)
    target = ContentService(db)
    idea = target.create_idea(
        source_type="festival",
        source_ref="synthetic-festival",
        title="Synthetic festival idea",
        created_by=creator.id,
    )
    asset = target.register_asset(
        ref="synthetic://image/1",
        source="own-library",
        licence="synthetic-licence-v1",
        created_by=creator.id,
        ai_generated=True,
    )
    assert asset.licence == "synthetic-licence-v1"
    assert asset.ai_generated is True

    draft = target.create_draft(
        idea_id=idea.id,
        channel="instagram",
        body="Synthetic caption",
        created_by=creator.id,
        asset_id=asset.id,
        now=NOW,
    )
    assert draft.status == "pending_approval"
    assert draft.price_claim_paise is None
    assert draft.approval_id is not None


def test_price_claims_require_live_verified_snapshots(db: Session) -> None:
    creator = make_user(db)
    target = ContentService(db)
    idea = target.create_idea(
        source_type="offer",
        source_ref="synthetic-offer",
        title="Synthetic offer idea",
        created_by=creator.id,
    )
    live = seed_snapshot(db, expires_at=NOW + timedelta(hours=2))

    verified = target.verify_price(live.id, 105_000, "INR", now=NOW)
    assert verified.verified and verified.total_paise == 105_000

    draft = target.create_draft(
        idea_id=idea.id,
        channel="email",
        body="Synthetic price caption",
        created_by=creator.id,
        price_claim_paise=105_000,
        price_snapshot_id=live.id,
        now=NOW,
    )
    assert draft.status == "pending_approval"
    assert draft.price_claim_paise == 105_000
    assert draft.price_claim_currency == "INR"

    with pytest.raises(PriceUnverifiableError):
        target.create_draft(
            idea_id=idea.id,
            channel="email",
            body="Mismatched price",
            created_by=creator.id,
            price_claim_paise=99_000,
            price_snapshot_id=live.id,
            now=NOW,
        )
    with pytest.raises(PriceUnverifiableError):
        target.create_draft(
            idea_id=idea.id,
            channel="email",
            body="No citation",
            created_by=creator.id,
            price_claim_paise=105_000,
            now=NOW,
        )

    expired = seed_snapshot(db, expires_at=NOW - timedelta(minutes=1))
    with pytest.raises(PriceUnverifiableError):
        target.create_draft(
            idea_id=idea.id,
            channel="email",
            body="Stale price",
            created_by=creator.id,
            price_claim_paise=105_000,
            price_snapshot_id=expired.id,
            now=NOW,
        )


def test_expired_asset_licence_blocks_a_draft(db: Session) -> None:
    creator = make_user(db)
    target = ContentService(db)
    idea = target.create_idea(
        source_type="seasonality",
        source_ref="synthetic-season",
        title="Synthetic seasonal idea",
        created_by=creator.id,
    )
    asset = target.register_asset(
        ref="synthetic://image/2",
        source="licensed-library",
        licence="expired-licence",
        licence_expires_at=date(2026, 1, 1),
        created_by=creator.id,
    )
    with pytest.raises(ContentConfigError):
        target.create_draft(
            idea_id=idea.id,
            channel="instagram",
            body="Caption with expired photo",
            created_by=creator.id,
            asset_id=asset.id,
            now=NOW,
        )


def test_database_blocks_price_claim_without_citation(db: Session) -> None:
    creator = make_user(db)
    target = ContentService(db)
    idea = target.create_idea(
        source_type="offer",
        source_ref="synthetic-offer",
        title="Idea",
        created_by=creator.id,
    )
    with pytest.raises(IntegrityError):
        db.execute(
            text(
                "INSERT INTO content_drafts "
                "(id, tenant_id, created_at, updated_at, idea_id, channel, body, "
                "price_claim_paise, status) "
                "VALUES (:id, :tenant, now(), now(), :idea, 'email', 'body', 100, 'draft')"
            ),
            {"id": uuid4(), "tenant": DEFAULT_TENANT_ID, "idea": idea.id},
        )
        db.flush()


def test_variant_drafts_are_human_written_and_approval_gated(db: Session) -> None:
    creator = make_user(db)
    target = ContentService(db)
    idea = target.create_idea(
        source_type="festival",
        source_ref="synthetic-festival",
        title="Festival variants",
        created_by=creator.id,
    )
    source = target.create_draft(
        idea_id=idea.id,
        channel="instagram",
        body="Synthetic first caption",
        created_by=creator.id,
        now=NOW,
    )
    variants = target.create_variant_drafts(
        source.id,
        variants=("Synthetic second caption", "Synthetic third caption"),
        created_by=creator.id,
        now=NOW,
    )
    assert len(variants) == 2
    assert all(item.status == "pending_approval" for item in variants)
    assert all(item.approval_id is not None for item in variants)
    assert [item.body for item in variants] == [
        "Synthetic second caption",
        "Synthetic third caption",
    ]
    with pytest.raises(ContentError):
        target.create_variant_drafts(source.id, variants=("   ",), created_by=creator.id, now=NOW)
