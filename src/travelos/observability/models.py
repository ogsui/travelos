"""Operational alerts and rehearsal records."""

from __future__ import annotations

from sqlalchemy import CheckConstraint, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from travelos.core.db import BaseTable

_ALERT_STATUSES = "'open', 'acknowledged', 'resolved'"
_DRILL_KINDS = "'backup_restore', 'rollback'"
_DRILL_STATUSES = "'passed', 'failed'"


class OpsAlert(BaseTable):
    __tablename__ = "ops_alerts"

    kind: Mapped[str] = mapped_column(String(40), nullable=False)
    severity: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="open", server_default="open"
    )
    reason_codes: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    metric_snapshot: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)

    __table_args__ = (
        CheckConstraint(f"status IN ({_ALERT_STATUSES})", name="ck_ops_alerts_status"),
        UniqueConstraint("tenant_id", "kind", "status", name="uq_ops_alerts_kind"),
    )


class OpsDrill(BaseTable):
    __tablename__ = "ops_drills"

    kind: Mapped[str] = mapped_column(String(30), nullable=False)
    digest: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    external_ref: Mapped[str] = mapped_column(String(300), nullable=False)
    performed_by_role: Mapped[str] = mapped_column(String(20), nullable=False)

    __table_args__ = (
        CheckConstraint(f"kind IN ({_DRILL_KINDS})", name="ck_ops_drills_kind"),
        CheckConstraint(f"status IN ({_DRILL_STATUSES})", name="ck_ops_drills_status"),
        UniqueConstraint("tenant_id", "kind", "digest", name="uq_ops_drills_digest"),
    )


__all__ = ["OpsAlert", "OpsDrill"]
