"""Unit tests for the pure helpers behind the approval subject read model."""

from __future__ import annotations

from travelos.approval.subject import fare_rules_from, requested_revision, requested_total
from travelos.core.money import Money


def test_requested_revision_accepts_only_a_positive_integer() -> None:
    assert requested_revision({"revision_number": 3}) == 3
    assert requested_revision({"revision_number": 0}) is None
    assert requested_revision({"revision_number": -1}) is None
    assert requested_revision({"revision_number": True}) is None
    assert requested_revision({"revision_number": "3"}) is None
    assert requested_revision({}) is None


def test_requested_total_requires_exact_paise_and_a_currency() -> None:
    assert requested_total({"total_paise": 123_45, "currency": "INR"}) == Money(123_45, "INR")
    assert requested_total({"total_paise": 123_45}) is None
    assert requested_total({"total_paise": True, "currency": "INR"}) is None
    assert requested_total({"total_paise": 1.5, "currency": "INR"}) is None
    assert requested_total({"total_paise": -1, "currency": "INR"}) is None
    assert requested_total({"total_paise": 100, "currency": "inr"}) is None
    assert requested_total({}) is None


def test_fare_rules_are_passed_through_uninterpreted() -> None:
    rules = {
        "cancellation": {
            "refundable": True,
            "cancellation_days": 7,
            "change_fee_paise": 0,
            "currency": "INR",
        }
    }
    assert fare_rules_from({"fare_rules": rules}) == rules
    assert fare_rules_from({"fare_rules": {}}) is None
    assert fare_rules_from({"fare_rules": "refundable"}) is None
    assert fare_rules_from({}) is None
