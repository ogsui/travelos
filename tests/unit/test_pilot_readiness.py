"""Unit tests for the deterministic live go-live checklist and startup gates."""

from __future__ import annotations

import pytest

from travelos.approval.matrix import CATALOG
from travelos.pilot.checklist import (
    GO_LIVE_ITEMS,
    checklist_digest,
    evaluate_readiness,
    validate_evidence,
    validate_scope,
)
from travelos.pilot.errors import PilotValidationError

CHANNEL = "email"


def full_evidence() -> dict[str, str]:
    return {item.key: f"synthetic-ref-{item.key}" for item in GO_LIVE_ITEMS}


def full_scope() -> dict[str, str]:
    return {
        "channel": CHANNEL,
        "product_reference": "synthetic-scope-product-doc",
        "staff_reference": "synthetic-scope-staff-roster",
        "owner_reference": "synthetic-owner-scope-approval",
    }


def evaluate(**overrides: object) -> object:
    params: dict[str, object] = {
        "evidence": full_evidence(),
        "scope": full_scope(),
        "shadow_go": True,
        "rollback_passed": True,
        "restore_passed": True,
        "stored_levels": {action: spec.default_level.value for action, spec in CATALOG.items()},
        "active_channel_flags": (CHANNEL,),
        "channel_stages": {CHANNEL: (1, "enabled")},
    }
    params.update(overrides)
    return evaluate_readiness(**params)  # type: ignore[arg-type]


def test_go_live_items_cover_the_docs_08_checklist_and_task_gates() -> None:
    keys = {item.key for item in GO_LIVE_ITEMS}
    assert keys == {
        "accountant_tax_templates",
        "legal_dpdp_review",
        "backup_restore_tested",
        "kill_switches_rehearsed",
        "on_call_plan",
        "llm_no_training_agreement",
        "locked_actions_verified",
        "staff_trained",
        "customer_disclosures_published",
        "shadow_go_no_go_signed",
        "rollback_rehearsed",
        "pilot_scope_approved",
        "staged_channel_plan",
    }
    assert len(GO_LIVE_ITEMS) == len(keys)


def test_evidence_and_scope_validation_reject_missing_blank_and_unknown_values() -> None:
    assert validate_evidence(full_evidence()) == full_evidence()
    assert validate_scope(full_scope()) == full_scope()

    with pytest.raises(PilotValidationError, match="missing"):
        validate_evidence({})
    with pytest.raises(PilotValidationError):
        validate_evidence({**full_evidence(), "extra_key": "synthetic"})
    with pytest.raises(PilotValidationError):
        validate_evidence({**full_evidence(), "on_call_plan": "   "})
    with pytest.raises(PilotValidationError):
        validate_evidence({**full_evidence(), "on_call_plan": "x" * 301})
    with pytest.raises(PilotValidationError):
        validate_scope({**full_scope(), "channel": "carrier_pigeon"})
    with pytest.raises(PilotValidationError):
        validate_scope({**full_scope(), "product_reference": "  "})
    with pytest.raises(PilotValidationError):
        validate_scope({"channel": CHANNEL})
    with pytest.raises(PilotValidationError):
        validate_scope({**full_scope(), "owner_reference": "x" * 301})


def test_checklist_digest_is_canonical_and_field_sensitive() -> None:
    first = checklist_digest(full_evidence(), full_scope())
    assert len(first) == 64
    assert first == checklist_digest(dict(reversed(list(full_evidence().items()))), full_scope())
    assert first != checklist_digest(
        {**full_evidence(), "on_call_plan": "different-ref"}, full_scope()
    )
    assert first != checklist_digest(
        full_evidence(), {**full_scope(), "owner_reference": "different-ref"}
    )


def test_readiness_is_ready_only_with_every_gate() -> None:
    report = evaluate()
    assert report.ready is True
    assert report.missing == ()
    assert report.locked_violations == ()
    assert report.autonomy_violations == ()
    assert all(item.passed for item in report.items)
    assert len(report.items) == len(GO_LIVE_ITEMS) + 4


@pytest.mark.parametrize(
    "overrides",
    [
        {"evidence": None},
        {"stored_levels": {}},
        {"shadow_go": False},
        {"rollback_passed": False},
        {"restore_passed": False},
        {"stored_levels": {"quote.send": "A2"}},
        {"stored_levels": {"booking.confirm": "A2"}},
        {"stored_levels": {"quote.below_floor": "A1"}},
        {"active_channel_flags": (CHANNEL, "whatsapp")},
        {"channel_stages": {CHANNEL: (1, "enabled"), "whatsapp": (2, "enabled")}},
        {"channel_stages": {CHANNEL: (2, "enabled")}},
        {"scope": {**full_scope(), "channel": "whatsapp"}},
    ],
)
def test_readiness_fails_closed_when_any_gate_is_missing(overrides: dict[str, object]) -> None:
    report = evaluate(**overrides)
    assert report.ready is False
    assert report.missing
    assert {item.key for item in report.items if not item.passed} == set(report.missing)


def test_readiness_reports_locked_and_autonomy_violations_explicitly() -> None:
    report = evaluate(stored_levels={"booking.confirm": "A2", "quote.send": "A3"})
    assert report.ready is False
    assert report.locked_violations == ("booking.confirm:A2",)
    assert "quote.send:A3 (above catalogue default)" in report.autonomy_violations
    assert "locked_actions_verified" in report.missing
    assert "all_actions_at_a1" in report.missing


def test_readiness_allows_planned_or_rolled_back_later_stages() -> None:
    report = evaluate(
        channel_stages={CHANNEL: (1, "enabled"), "whatsapp": (2, "planned")},
    )
    assert report.ready is True
    rolled_back = evaluate(
        channel_stages={CHANNEL: (1, "enabled"), "whatsapp": (2, "rolled_back")},
    )
    assert rolled_back.ready is True
