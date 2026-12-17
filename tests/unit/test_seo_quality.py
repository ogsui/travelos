"""Pure SEO quality gates and the mock Search Console port."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from travelos.seo.adapters import (
    MockSearchConsole,
    QueryRow,
    SearchConsoleConfigError,
    search_console_port,
)
from travelos.seo.quality import check_quality, requires_staff_verification, similarity


def test_similarity_uses_word_overlap_without_case_or_punctuation() -> None:
    assert similarity("Family holidays in Kerala", "family HOLIDAYS, in Kerala!") == pytest.approx(
        1.0
    )
    assert similarity("Beach holidays", "Tax filing rules") == 0.0
    assert similarity("", "") == 0.0


def test_quality_requires_sources_length_and_a_unique_body() -> None:
    body = " ".join(["family", "holiday", "planning"] * 40)
    result = check_quality(
        body=body,
        sources=["https://example.test/source"],
        threshold=0.8,
        min_words=50,
        candidates={},
    )
    assert result.passed

    no_sources = check_quality(body=body, sources=[], threshold=0.8, min_words=50, candidates={})
    assert "no_sources" in no_sources.reasons

    short = check_quality(
        body="too short", sources=["ref"], threshold=0.8, min_words=50, candidates={}
    )
    assert "too_short" in short.reasons

    duplicate = check_quality(
        body=body,
        sources=["ref"],
        threshold=0.8,
        min_words=50,
        candidates={"older": body.upper()},
    )
    assert "near_duplicate" in duplicate.reasons
    assert duplicate.near_duplicate_of == "older"


def test_quality_rejects_invalid_policy_values() -> None:
    with pytest.raises(ValueError, match="threshold"):
        check_quality(body="a b", sources=["ref"], threshold=0, min_words=1, candidates={})
    with pytest.raises(ValueError, match="min_words"):
        check_quality(body="a b", sources=["ref"], threshold=0.8, min_words=0, candidates={})


def test_visa_and_legal_pages_need_staff_verification() -> None:
    assert requires_staff_verification("visa")
    assert requires_staff_verification("legal")
    assert not requires_staff_verification("destination_guide")
    assert not requires_staff_verification("faq")
    with pytest.raises(ValueError, match="unknown"):
        requires_staff_verification("invented")


def test_search_console_port_fails_closed_without_owner_access() -> None:
    with pytest.raises(SearchConsoleConfigError, match="NEEDS_CONFIG"):
        search_console_port(enabled=False)


def test_mock_search_console_is_deterministic_and_bounded() -> None:
    rows = (
        QueryRow("family holiday kerala", 90, 4),
        QueryRow("visa documents", 50, 2),
        QueryRow("unused query", 10, 0),
    )
    adapter = MockSearchConsole(rows)
    now = datetime.now(UTC)
    assert adapter.top_queries(now - timedelta(days=7), 2) == rows[:2]
    assert adapter.top_queries(now, 2) == rows[:2]
    with pytest.raises(ValueError, match="limit"):
        adapter.top_queries(now, 0)
