"""Unit tests for the pure draft-edit rules."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from travelos.inquiry.drafts import MAX_BODY_CHARS, DraftValidationError, clean_body, is_editable
from travelos.inquiry.models import MessageDraft


def draft(**overrides: object) -> MessageDraft:
    values: dict[str, object] = {
        "inquiry_id": uuid4(),
        "channel": "whatsapp",
        "body": "Please share your travel dates.",
        "status": "draft",
        "approval_id": None,
        "sent_at": None,
    }
    values.update(overrides)
    return MessageDraft(**values)  # type: ignore[arg-type]


def test_only_a_plain_unsent_draft_is_editable() -> None:
    assert is_editable(draft()) is True
    assert is_editable(draft(status="approved")) is False
    assert is_editable(draft(status="rejected")) is False
    now = datetime.now(UTC)
    assert is_editable(draft(status="sent", sent_at=now)) is False
    assert is_editable(draft(approval_id=uuid4())) is False
    # A stale timestamp with a non-sent status must not silently allow an edit.
    assert is_editable(draft(sent_at=now)) is False


def test_clean_body_keeps_line_breaks_but_rejects_control_characters() -> None:
    assert clean_body("  Hello\nthere\tfriend  ") == "Hello\nthere\tfriend"


@pytest.mark.parametrize("body", ["", "   ", "\n\t", "hello\x00world", "hello\x1bworld"])
def test_clean_body_rejects_blank_and_control_only_text(body: str) -> None:
    with pytest.raises(DraftValidationError):
        clean_body(body)


def test_clean_body_rejects_a_very_long_replacement() -> None:
    with pytest.raises(DraftValidationError):
        clean_body("x" * (MAX_BODY_CHARS + 1))
