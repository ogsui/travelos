"""Pure live go-live checklist evaluation and evidence validation (task 040).

This module is deterministic: no LLM, no network, no default "passed" gate.
Evidence is an owner-supplied reference string (a document/ticket pointer),
never legal wording, credentials or customer data.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass

from travelos.approval.matrix import CATALOG, AutonomyLevel
from travelos.core.config import KillSwitches
from travelos.pilot.errors import PilotValidationError

SCOPE_CHANNELS = frozenset(
    {
        "whatsapp",
        "email",
        "sms",
        "instagram",
        "facebook",
        "google_business",
        "web_form",
    }
)
assert set(KillSwitches.switch_names()) >= SCOPE_CHANNELS

MAX_REF_LENGTH = 300
SCOPE_KEYS = ("channel", "product_reference", "staff_reference", "owner_reference")


@dataclass(frozen=True, slots=True)
class ChecklistItemSpec:
    key: str
    label: str
    description: str


# The nine go-live checklist items from docs/08 plus the task 040 gates.
GO_LIVE_ITEMS: tuple[ChecklistItemSpec, ...] = (
    ChecklistItemSpec(
        "accountant_tax_templates",
        "Accountant signed tax tables and invoice templates",
        "Owner-supplied reference to the accountant's sign-off.",
    ),
    ChecklistItemSpec(
        "legal_dpdp_review",
        "Lawyer reviewed consent/DPDP/marketing setup",
        "Owner-supplied reference to counsel's review.",
    ),
    ChecklistItemSpec(
        "backup_restore_tested",
        "Backups restore-tested",
        "Evidence reference plus a passed backup_restore rehearsal in ops_drills.",
    ),
    ChecklistItemSpec(
        "kill_switches_rehearsed",
        "Kill switches rehearsed",
        "Owner-supplied reference to the rehearsal record.",
    ),
    ChecklistItemSpec(
        "on_call_plan",
        "On-call plan",
        "Owner-supplied reference to the on-call roster and escalation path.",
    ),
    ChecklistItemSpec(
        "llm_no_training_agreement",
        "No-training LLM agreement in place",
        "Owner-supplied reference to the provider agreement.",
    ),
    ChecklistItemSpec(
        "locked_actions_verified",
        "All LOCKED actions verified in staging",
        "Evidence reference plus no stored level above A1 and no LOCKED override.",
    ),
    ChecklistItemSpec(
        "staff_trained",
        "Staff trained",
        "Owner-supplied reference to training completion; see docs/STAFF_TRAINING.md.",
    ),
    ChecklistItemSpec(
        "customer_disclosures_published",
        "Customer-facing disclosures published",
        "Owner-supplied reference to approved AI-assistance and privacy notices.",
    ),
    ChecklistItemSpec(
        "shadow_go_no_go_signed",
        "Shadow run signed go by the owner",
        "Evidence reference plus a ready go decision in shadow_go_no_go.",
    ),
    ChecklistItemSpec(
        "rollback_rehearsed",
        "Rollback rehearsed",
        "Evidence reference plus a passed rollback rehearsal in ops_drills.",
    ),
    ChecklistItemSpec(
        "pilot_scope_approved",
        "Narrow pilot scope approved by the owner",
        "Owner-supplied single channel, product scope, staff roster and approval references.",
    ),
    ChecklistItemSpec(
        "staged_channel_plan",
        "Staged channel enablement recorded",
        "Evidence reference plus stage 1 enabled and no out-of-order enablement.",
    ),
)

STRUCTURAL_ITEMS: tuple[tuple[str, str, str], ...] = (
    (
        "autonomy_policies_seeded",
        "Every catalogue action has a stored autonomy policy",
        "The owner's seeded policy table covers every action in the approval matrix.",
    ),
    (
        "all_actions_at_a1",
        "Every action starts at A1 or A0",
        "Stored autonomy policies never exceed A1 and LOCKED actions stay at catalogue defaults.",
    ),
    (
        "single_staged_channel",
        "Exactly one channel enabled in stage 1",
        "The enabled channel matches the approved pilot scope; later stages stay planned or rolled back.",
    ),
    (
        "no_unstaged_flags",
        "No active channel flag outside the staged plan",
        "Every effective channel kill switch must be recorded as stage 1 enabled.",
    ),
)

_REQUIRED_KEYS = frozenset(item.key for item in GO_LIVE_ITEMS)


@dataclass(frozen=True, slots=True)
class ReadinessItem:
    key: str
    label: str
    passed: bool
    detail: str


@dataclass(frozen=True, slots=True)
class ReadinessReport:
    ready: bool
    items: tuple[ReadinessItem, ...]
    missing: tuple[str, ...]
    locked_violations: tuple[str, ...]
    autonomy_violations: tuple[str, ...]

    def to_dict(self) -> dict[str, object]:
        return {
            "ready": self.ready,
            "items": [
                {"key": item.key, "label": item.label, "passed": item.passed, "detail": item.detail}
                for item in self.items
            ],
            "missing": list(self.missing),
            "locked_violations": list(self.locked_violations),
            "autonomy_violations": list(self.autonomy_violations),
        }


def _clean_ref(value: object, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise PilotValidationError(f"{label} must be a non-blank reference")
    cleaned = value.strip()
    if len(cleaned) > MAX_REF_LENGTH:
        raise PilotValidationError(f"{label} exceeds {MAX_REF_LENGTH} characters")
    if any(ord(char) < 32 for char in cleaned):
        raise PilotValidationError(f"{label} contains control characters")
    return cleaned


def validate_evidence(items: object) -> dict[str, str]:
    """Require exactly one non-blank reference for every go-live checklist item."""

    if not isinstance(items, Mapping):
        raise PilotValidationError("items must be a mapping of checklist keys to references")
    keys = set(items)
    missing = sorted(_REQUIRED_KEYS - keys)
    unknown = sorted(keys - _REQUIRED_KEYS)
    if missing:
        raise PilotValidationError("missing checklist items: " + ", ".join(missing))
    if unknown:
        raise PilotValidationError("unknown checklist items: " + ", ".join(unknown))
    return {key: _clean_ref(items[key], key) for key in sorted(_REQUIRED_KEYS)}


def validate_scope(scope: object) -> dict[str, str]:
    """Require owner-supplied references for the narrow pilot scope."""

    if not isinstance(scope, Mapping):
        raise PilotValidationError("scope must be a mapping")
    missing = sorted(set(SCOPE_KEYS) - set(scope))
    unknown = sorted(set(scope) - set(SCOPE_KEYS))
    if missing:
        raise PilotValidationError("missing scope fields: " + ", ".join(missing))
    if unknown:
        raise PilotValidationError("unknown scope fields: " + ", ".join(unknown))
    cleaned = {key: _clean_ref(scope[key], key) for key in SCOPE_KEYS}
    if cleaned["channel"] not in SCOPE_CHANNELS:
        raise PilotValidationError("scope channel is not a known channel kill switch")
    return cleaned


STAGE_STATUSES = frozenset({"planned", "enabled", "rolled_back"})


def validate_channel_stage(
    channel: object, stage_order: object, status: object, evidence_ref: object
) -> tuple[str, int, str, str]:
    """Validate an owner-recorded rollout stage; never enables a kill switch."""

    if not isinstance(channel, str) or channel not in SCOPE_CHANNELS:
        raise PilotValidationError("channel is not a known channel kill switch")
    if (
        isinstance(stage_order, bool)
        or not isinstance(stage_order, int)
        or not 1 <= stage_order <= 20
    ):
        raise PilotValidationError("stage_order must be an integer from 1 to 20")
    if not isinstance(status, str) or status not in STAGE_STATUSES:
        raise PilotValidationError("status must be planned, enabled or rolled_back")
    return channel, stage_order, status, _clean_ref(evidence_ref, "evidence_ref")


def checklist_digest(evidence: Mapping[str, str], scope: Mapping[str, str]) -> str:
    """Canonical SHA-256 over evidence and scope; order-independent."""

    payload = {
        "items": sorted(evidence.items()),
        "scope": sorted(scope.items()),
        "version": 1,
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _autonomy_violations(
    stored_levels: Mapping[str, str],
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    locked: list[str] = []
    autonomy: list[str] = []
    for action, level_value in sorted(stored_levels.items()):
        try:
            level = AutonomyLevel(level_value)
        except ValueError:
            autonomy.append(f"{action}:{level_value}")
            continue
        spec = CATALOG.get(action)
        if spec is None:
            autonomy.append(f"{action}:{level.value}")
            continue
        if spec.locked and level is not spec.default_level:
            locked.append(f"{action}:{level.value}")
        if level.rank > spec.default_level.rank:
            autonomy.append(f"{action}:{level.value} (above catalogue default)")
        if (
            spec.may_graduate
            and spec.default_level is AutonomyLevel.A1
            and level.rank > AutonomyLevel.A1.rank
        ):
            autonomy.append(f"{action}:{level.value} (pilot requires A1)")
    return tuple(locked), tuple(autonomy)


def evaluate_readiness(
    *,
    evidence: Mapping[str, str] | None,
    scope: Mapping[str, str] | None,
    shadow_go: bool,
    rollback_passed: bool,
    restore_passed: bool,
    stored_levels: Mapping[str, str],
    active_channel_flags: tuple[str, ...],
    channel_stages: Mapping[str, tuple[int, str]],
) -> ReadinessReport:
    """Evaluate every live-startup gate from recorded state; never default to ready."""

    locked_violations, autonomy_violations = _autonomy_violations(stored_levels)
    scope_valid = (
        scope is not None
        and all(_clean_safe(scope.get(key)) for key in SCOPE_KEYS)
        and scope.get("channel") in SCOPE_CHANNELS
    )
    enabled_stages = [
        (channel, order)
        for channel, (order, status) in sorted(channel_stages.items())
        if status == "enabled"
    ]
    scope_channel = scope.get("channel") if scope else None
    single_stage = bool(scope_valid) and enabled_stages == [(scope_channel, 1)]
    enabled_names = {channel for channel, order in enabled_stages if order == 1}
    flags_valid = (
        set(active_channel_flags) <= enabled_names and set(active_channel_flags) <= SCOPE_CHANNELS
    )

    def has(key: str) -> bool:
        return bool(evidence and evidence.get(key))

    gates: dict[str, bool] = {
        "accountant_tax_templates": has("accountant_tax_templates"),
        "legal_dpdp_review": has("legal_dpdp_review"),
        "backup_restore_tested": has("backup_restore_tested") and restore_passed,
        "kill_switches_rehearsed": has("kill_switches_rehearsed"),
        "on_call_plan": has("on_call_plan"),
        "llm_no_training_agreement": has("llm_no_training_agreement"),
        "locked_actions_verified": (
            has("locked_actions_verified") and not locked_violations and not autonomy_violations
        ),
        "staff_trained": has("staff_trained"),
        "customer_disclosures_published": has("customer_disclosures_published"),
        "shadow_go_no_go_signed": has("shadow_go_no_go_signed") and shadow_go,
        "rollback_rehearsed": has("rollback_rehearsed") and rollback_passed,
        "pilot_scope_approved": has("pilot_scope_approved") and scope_valid,
        "staged_channel_plan": has("staged_channel_plan") and single_stage,
        "autonomy_policies_seeded": set(CATALOG) <= set(stored_levels),
        "all_actions_at_a1": not autonomy_violations,
        "single_staged_channel": single_stage,
        "no_unstaged_flags": flags_valid,
    }

    descriptions: dict[str, str] = {item.key: item.description for item in GO_LIVE_ITEMS}
    labels: dict[str, str] = {item.key: item.label for item in GO_LIVE_ITEMS}
    for key, label, description in STRUCTURAL_ITEMS:
        descriptions[key] = description
        labels[key] = label

    items = tuple(
        ReadinessItem(
            key=key,
            label=labels[key],
            passed=gates[key],
            detail=descriptions[key] if gates[key] else f"Not satisfied: {descriptions[key]}",
        )
        for key in gates
    )
    missing = tuple(item.key for item in items if not item.passed)
    return ReadinessReport(
        ready=not missing,
        items=items,
        missing=missing,
        locked_violations=locked_violations,
        autonomy_violations=autonomy_violations,
    )


def _clean_safe(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip()) and len(value.strip()) <= MAX_REF_LENGTH
