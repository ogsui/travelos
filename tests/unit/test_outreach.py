"""Unit tests for deterministic outreach A/B assignment (task 026a)."""

from __future__ import annotations

from uuid import UUID

import pytest

from travelos.outreach.service import OutreachError, variant_for

CAMPAIGN = UUID("01950000-0000-7000-8000-000000000001")
A = UUID("01950000-0000-7000-8000-0000000000aa")
B = UUID("01950000-0000-7000-8000-0000000000bb")


def test_assignment_is_reproducible_and_two_sided_in_a_large_sample() -> None:
    assert variant_for(CAMPAIGN, A) == variant_for(CAMPAIGN, A)
    variants = {variant_for(CAMPAIGN, UUID(int=index)) for index in range(1, 40)}
    assert variants == {"A", "B"}
    assert variant_for(CAMPAIGN, A, variants=1) == "A"


def test_only_single_or_ab_variants_are_supported() -> None:
    with pytest.raises(OutreachError):
        variant_for(CAMPAIGN, A, variants=3)
