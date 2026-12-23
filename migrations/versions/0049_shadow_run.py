"""add 30-day shadow run tables

Revision ID: 0049
Revises: 0048

Intakes copy real inquiries read-only into the shadow run, staff feedback records
what the agency actually did, weekly reports store deterministic aggregates plus
encrypted markdown, and owner go/no-go sign-offs are append-only history.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0049"
down_revision: str | None = "0048"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TENANT_DEFAULT = sa.text("'00000000-0000-0000-0000-000000000001'::uuid")
_CHANNELS = (
    "'whatsapp', 'email', 'sms', 'phone', 'instagram', 'facebook', 'google_business', 'web_form'"
)
_INTAKE_METHODS = "'forwarded', 'mirror'"
_ACCURACY = "'accurate', 'minor_edits', 'major_edits', 'incorrect', 'not_used'"
_DECISIONS = "'go', 'no_go'"


def _common() -> list[sa.Column]:
    return [
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            server_default=_TENANT_DEFAULT,
            nullable=False,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    ]


def upgrade() -> None:
    op.create_table(
        "shadow_intakes",
        *_common(),
        sa.Column("channel", sa.String(20), nullable=False),
        sa.Column("external_id", sa.String(255), nullable=False),
        sa.Column("intake_method", sa.String(20), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("received_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("message_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("inquiry_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["received_by"],
            ["users.id"],
            name="fk_shadow_intakes_received_by_users",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["message_id"],
            ["messages.id"],
            name="fk_shadow_intakes_message_id_messages",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["inquiry_id"],
            ["inquiries.id"],
            name="fk_shadow_intakes_inquiry_id_inquiries",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(f"channel IN ({_CHANNELS})", name="ck_shadow_intakes_channel"),
        sa.CheckConstraint(
            f"intake_method IN ({_INTAKE_METHODS})", name="ck_shadow_intakes_intake_method"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_shadow_intakes"),
        sa.UniqueConstraint(
            "tenant_id", "channel", "external_id", name="uq_shadow_intakes_external"
        ),
        sa.UniqueConstraint("tenant_id", "message_id", name="uq_shadow_intakes_message"),
        sa.UniqueConstraint("tenant_id", "inquiry_id", name="uq_shadow_intakes_inquiry"),
    )
    op.create_index(
        "ix_shadow_intakes_tenant_occurred",
        "shadow_intakes",
        ["tenant_id", "occurred_at"],
    )

    op.create_table(
        "shadow_feedback",
        *_common(),
        sa.Column("intake_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("accuracy", sa.String(20), nullable=False),
        sa.Column("actual_action", sa.Text(), nullable=False),
        sa.Column("changed_what", sa.Text(), nullable=True),
        sa.Column("change_reason", sa.Text(), nullable=True),
        sa.Column("near_miss", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("near_miss_detail", sa.Text(), nullable=True),
        sa.Column("staff_minutes", sa.Integer(), nullable=False),
        sa.Column("system_seconds", sa.Integer(), nullable=True),
        sa.Column("staff_total_paise", sa.BigInteger(), nullable=True),
        sa.Column("system_total_paise", sa.BigInteger(), nullable=True),
        sa.Column("currency", sa.CHAR(3), nullable=True),
        sa.Column("staff_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["intake_id"],
            ["shadow_intakes.id"],
            name="fk_shadow_feedback_intake_id_shadow_intakes",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["staff_user_id"],
            ["users.id"],
            name="fk_shadow_feedback_staff_user_id_users",
            ondelete="SET NULL",
        ),
        sa.CheckConstraint(f"accuracy IN ({_ACCURACY})", name="ck_shadow_feedback_accuracy"),
        sa.CheckConstraint(
            "staff_minutes >= 0", name="ck_shadow_feedback_staff_minutes_non_negative"
        ),
        sa.CheckConstraint(
            "system_seconds IS NULL OR system_seconds >= 0",
            name="ck_shadow_feedback_system_seconds_non_negative",
        ),
        sa.CheckConstraint(
            "staff_total_paise IS NULL OR staff_total_paise >= 0",
            name="ck_shadow_feedback_staff_total_non_negative",
        ),
        sa.CheckConstraint(
            "system_total_paise IS NULL OR system_total_paise >= 0",
            name="ck_shadow_feedback_system_total_non_negative",
        ),
        sa.CheckConstraint(
            "(staff_total_paise IS NULL) = (system_total_paise IS NULL)",
            name="ck_shadow_feedback_totals_pair",
        ),
        sa.CheckConstraint(
            "(staff_total_paise IS NULL) = (currency IS NULL)",
            name="ck_shadow_feedback_currency_pair",
        ),
        sa.CheckConstraint(
            "currency IS NULL OR currency ~ '^[A-Z]{3}$'",
            name="ck_shadow_feedback_currency_format",
        ),
        sa.CheckConstraint(
            "(changed_what IS NULL) = (change_reason IS NULL)",
            name="ck_shadow_feedback_changed_pair",
        ),
        sa.CheckConstraint(
            "(near_miss AND near_miss_detail IS NOT NULL) OR "
            "(NOT near_miss AND near_miss_detail IS NULL)",
            name="ck_shadow_feedback_near_miss_detail",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_shadow_feedback"),
        sa.UniqueConstraint("tenant_id", "intake_id", name="uq_shadow_feedback_intake"),
    )
    op.create_index(
        "ix_shadow_feedback_tenant_recorded",
        "shadow_feedback",
        ["tenant_id", "recorded_at"],
    )

    op.create_table(
        "shadow_weekly_reports",
        *_common(),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("summary", postgresql.JSONB(), nullable=False),
        sa.Column("generated_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "generated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["generated_by"],
            ["users.id"],
            name="fk_shadow_weekly_reports_generated_by_users",
            ondelete="SET NULL",
        ),
        sa.CheckConstraint(
            "EXTRACT(ISODOW FROM period_start) = 1",
            name="ck_shadow_weekly_reports_period_start_monday",
        ),
        sa.CheckConstraint(
            "period_end = period_start + 7",
            name="ck_shadow_weekly_reports_period_seven_days",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_shadow_weekly_reports"),
        sa.UniqueConstraint("tenant_id", "period_start", name="uq_shadow_weekly_reports_period"),
    )

    op.create_table(
        "shadow_go_no_go",
        *_common(),
        sa.Column("decision", sa.String(10), nullable=False),
        sa.Column("checklist", postgresql.JSONB(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("signed_by", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "signed_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["signed_by"],
            ["users.id"],
            name="fk_shadow_go_no_go_signed_by_users",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(f"decision IN ({_DECISIONS})", name="ck_shadow_go_no_go_decision"),
        sa.CheckConstraint(
            "decision <> 'go' OR checklist ->> 'ready' = 'true'",
            name="ck_shadow_go_no_go_go_requires_ready",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_shadow_go_no_go"),
    )
    op.create_index(
        "ix_shadow_go_no_go_tenant_signed",
        "shadow_go_no_go",
        ["tenant_id", "signed_at"],
    )
    op.execute(
        """
        CREATE TRIGGER shadow_go_no_go_block_mutation
        BEFORE UPDATE OR DELETE ON shadow_go_no_go
        FOR EACH ROW EXECUTE FUNCTION travelos_block_append_only()
        """
    )
    op.execute(
        """
        CREATE TRIGGER shadow_go_no_go_block_truncate
        BEFORE TRUNCATE ON shadow_go_no_go
        FOR EACH STATEMENT EXECUTE FUNCTION travelos_block_append_only()
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS shadow_go_no_go_block_truncate ON shadow_go_no_go")
    op.execute("DROP TRIGGER IF EXISTS shadow_go_no_go_block_mutation ON shadow_go_no_go")
    op.drop_index("ix_shadow_go_no_go_tenant_signed", table_name="shadow_go_no_go")
    op.drop_table("shadow_go_no_go")
    op.drop_table("shadow_weekly_reports")
    op.drop_index("ix_shadow_feedback_tenant_recorded", table_name="shadow_feedback")
    op.drop_table("shadow_feedback")
    op.drop_index("ix_shadow_intakes_tenant_occurred", table_name="shadow_intakes")
    op.drop_table("shadow_intakes")
