"""Unit tests for slot filling, AI labels and brand-voice lint (task 027b)."""

from __future__ import annotations

from uuid import uuid4

import pytest

from travelos.marketing.models import ContentAsset, ContentIdea
from travelos.marketing.render import TemplateError, asset_label, fill_slots, video_script
from travelos.marketing.voice import VoiceConfigError, lint_voice


def test_slot_filling_refuses_missing_and_unknown_slots() -> None:
    assert fill_slots("{{city}} in {{month}}", {"city": "Goa", "month": "February"}) == (
        "Goa in February"
    )
    with pytest.raises(TemplateError, match="missing=month"):
        fill_slots("{{city}} in {{month}}", {"city": "Goa"})
    with pytest.raises(TemplateError, match="unknown=extra"):
        fill_slots("{{city}}", {"city": "Goa", "extra": "x"})


def test_video_script_labels_ai_assets_and_keeps_licences() -> None:
    idea = ContentIdea(
        id=uuid4(),
        source_type="offer",
        source_ref="synthetic",
        title="Synthetic trip",
        status="new",
    )
    ai = ContentAsset(
        id=uuid4(),
        ref="synthetic://image/ai",
        source="generated",
        licence="synthetic-licence",
        ai_generated=True,
    )
    licensed = ContentAsset(
        id=uuid4(),
        ref="synthetic://image/own",
        source="own-library",
        licence="synthetic-licence",
        ai_generated=False,
    )
    assert asset_label(ai) == "AI-generated"
    assert asset_label(licensed) is None

    script = video_script(
        idea,
        template="{{city}} in {{month}}",
        slots={"city": "Goa", "month": "February"},
        assets=(ai, licensed),
    )
    scenes = script["scenes"]
    assert isinstance(scenes, list)
    assert scenes[0]["caption"] == "Goa in February"
    assert scenes[0]["assets"][0]["label"] == "AI-generated"
    assert scenes[0]["assets"][1]["label"] is None


def test_voice_lint_needs_owner_samples() -> None:
    with pytest.raises(VoiceConfigError):
        lint_voice("Warm and simple copy.", [])
    samples = ["Warm and simple copy for families."]
    assert lint_voice("Short friendly note.", samples).passed
    assert (
        "sentence_too_long_for_approved_voice"
        in lint_voice(" ".join(["very"] * 40), samples).reasons
    )
