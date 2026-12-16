"""Unit tests for deterministic comment/DM triage (task 028b)."""

from __future__ import annotations

from travelos.social.service import triage


def test_complaints_win_over_thanks_and_faq() -> None:
    assert triage("I want a refund, this is the worst") == "complaint"
    assert triage("Thanks, but I need a refund") == "complaint"


def test_thanks_before_faq() -> None:
    assert triage("Thanks so much, lovely trip!") == "thanks"
    assert triage("How much is the Goa package?") == "faq"


def test_question_marks_and_faq_keywords() -> None:
    assert triage("What is the price?") == "faq"
    assert triage("Please share the itinerary") == "faq"


def test_unknown_text_is_other() -> None:
    assert triage("Just saying hello") == "other"
