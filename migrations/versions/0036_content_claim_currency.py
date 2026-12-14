"""add currency to content price claims

Revision ID: 0036
Revises: 0035

Every integer-paise column needs an ISO currency partner. The price snapshot
still supplies the authoritative currency; this column records the currency the
draft claimed so the two can be compared.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0036"
down_revision: str | None = "0035"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_CURRENCY = "'^[A-Z]{3}$'"


def upgrade() -> None:
    op.add_column(
        "content_drafts", sa.Column("price_claim_currency", sa.CHAR(length=3), nullable=True)
    )
    op.create_check_constraint(
        "ck_content_drafts_price_claim_currency",
        "content_drafts",
        "price_claim_currency IS NULL OR price_claim_currency ~ " + _CURRENCY,
    )


def downgrade() -> None:
    op.drop_constraint("ck_content_drafts_price_claim_currency", "content_drafts", type_="check")
    op.drop_column("content_drafts", "price_claim_currency")
