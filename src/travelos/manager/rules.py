"""Pure manager rules; all timing and graduation policy values are supplied."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from travelos.approval.errors import UnknownActionError
from travelos.approval.matrix import AutonomyLevel, get_spec

_PRIORITY = {"urgent": 0, "high": 1, "normal": 2, "low": 3}
_PROMOTION_INSTANCES = 100
_PROMOTION_RATE_BPS = 9500
_DEMOTION_RATE_BPS = 8500
_DEMOTION_INSTANCE_WINDOW = 50


@dataclass(frozen=True, slots=True)
class GraduationProposalIn:
    action_type: str
    direction: str
    from_level: str
    to_level: str
    reason_codes: tuple[str, ...]
    evidence: dict[str, int]
    applied: bool = False


def priority_rank(priority: str) -> int:
    if priority not in _PRIORITY:
        raise ValueError(f"unknown priority: {priority!r}")
    return _PRIORITY[priority]


def is_stuck(updated_at: datetime, now: datetime, *, max_age: timedelta) -> bool:
    if max_age <= timedelta(0):
        raise ValueError("max_age must be positive")
    return updated_at <= now - max_age


_LEVELS = (AutonomyLevel.A0, AutonomyLevel.A1, AutonomyLevel.A2, AutonomyLevel.A3)


def _next(level: AutonomyLevel, *, direction: str) -> AutonomyLevel:
    rank = _LEVELS.index(level) + (1 if direction == "promote" else -1)
    return _LEVELS[max(0, min(rank, len(_LEVELS) - 1))]


def evaluate_graduation(rows: Sequence[Mapping[str, object]]) -> tuple[GraduationProposalIn, ...]:
    """Apply the docs/05 graduation rules; never changes a stored policy."""

    grouped: dict[str, list[Mapping[str, object]]] = {}
    for row in rows:
        action = str(row.get("action_type", ""))
        if action:
            grouped.setdefault(action, []).append(row)

    proposals: list[GraduationProposalIn] = []
    for action_type in sorted(grouped):
        group = grouped[action_type]
        try:
            spec = get_spec(action_type)
        except UnknownActionError:
            continue
        if spec.locked:
            continue

        def count(rows: list[Mapping[str, object]], key: str) -> int:
            return sum(value for row in rows if isinstance((value := row.get(key)), int))

        proposals_count = count(group, "proposals")
        approved = count(group, "approved_unchanged")
        incidents = count(group, "incidents")
        stored_level = group[-1].get("level")
        current = AutonomyLevel(str(stored_level) if stored_level else spec.default_level.value)
        evidence = {
            "proposals": proposals_count,
            "approved_unchanged": approved,
            "incidents": incidents,
        }
        rate_bps = approved * 10_000 // proposals_count if proposals_count else 0

        direction: str | None = None
        reasons: tuple[str, ...] = ()
        if incidents > 0:
            direction, reasons = "demote", ("incidents_in_window", "owner_approval_required")
        elif proposals_count >= _DEMOTION_INSTANCE_WINDOW and rate_bps < _DEMOTION_RATE_BPS:
            direction, reasons = "demote", ("approval_rate_below_floor", "owner_approval_required")
        elif (
            proposals_count >= _PROMOTION_INSTANCES
            and rate_bps >= _PROMOTION_RATE_BPS
            and incidents == 0
        ):
            candidate = _next(current, direction="promote")
            if candidate.rank > spec.max_level.rank:
                candidate = spec.max_level
            if candidate != current:
                direction, reasons = (
                    "promote",
                    ("graduation_criteria_met", "owner_approval_required"),
                )

        if direction is None:
            continue
        target = _next(current, direction=direction)
        if direction == "promote" and target.rank > spec.max_level.rank:
            target = spec.max_level
        if target == current:
            continue
        proposals.append(
            GraduationProposalIn(
                action_type=action_type,
                direction=direction,
                from_level=current.value,
                to_level=target.value,
                reason_codes=reasons,
                evidence=evidence,
            )
        )
    return tuple(proposals)
