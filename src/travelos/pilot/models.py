"""Pilot go-live checklist and staged channel records (task 040)."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    event,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, Mapper, mapped_column

from travelos.core.db import BaseTable
from travelos.core.errors import AppendOnlyError

_CHANNEL_STATUSES = "'planned', 'enabled', 'rolled_back'"


class PilotGoLiveChecklist(BaseTable):
    """An append-only owner sign-off of the go-live evidence references."""

    __tablename__ = "pilot_go_live_checklists"

    items: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    scope: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    digest: Mapped[str] = mapped_column(String(64), nullable=False)
    signed_by: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    signed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        UniqueConstraint("tenant_id", "digest", name="uq_pilot_go_live_checklists_digest"),
        Index("ix_pilot_go_live_checklists_tenant_signed", "tenant_id", "signed_at"),
    )


class PilotChannelStage(BaseTable):
    """Owner-recorded channel rollout stage. Never changes kill switches itself."""

    __tablename__ = "pilot_channel_stages"

    channel: Mapped[str] = mapped_column(String(40), nullable=False)
    stage_order: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    evidence_ref: Mapped[str] = mapped_column(String(300), nullable=False)
    decided_by: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    decided_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint("stage_order >= 1", name="stage_order_positive"),
        CheckConstraint(f"status IN ({_CHANNEL_STATUSES})", name="channel_stage_status"),
        UniqueConstraint("tenant_id", "channel", name="uq_pilot_channel_stages_channel"),
        UniqueConstraint("tenant_id", "stage_order", name="uq_pilot_channel_stages_order"),
    )


def _block_update(
    _mapper: Mapper[PilotGoLiveChecklist],
    _connection: Any,
    _target: PilotGoLiveChecklist,
) -> None:
    raise AppendOnlyError("pilot_go_live_checklists is append-only: UPDATE is forbidden")


def _block_delete(
    _mapper: Mapper[PilotGoLiveChecklist],
    _connection: Any,
    _target: PilotGoLiveChecklist,
) -> None:
    raise AppendOnlyError("pilot_go_live_checklists is append-only: DELETE is forbidden")


event.listen(PilotGoLiveChecklist, "before_update", _block_update)
event.listen(PilotGoLiveChecklist, "before_delete", _block_delete)


__all__ = ["PilotChannelStage", "PilotGoLiveChecklist"]
