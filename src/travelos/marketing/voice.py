"""Brand-voice lint (task 027b).

Owner-approved samples are required: without them the lint fails closed with
NEEDS_CONFIG instead of inventing a brand voice. The check is deterministic and
reports typed reason codes only.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

_MAX_SENTENCE_WORDS_FACTOR = 2


class VoiceConfigError(Exception):
    """No approved samples were supplied; fail closed."""


@dataclass(frozen=True, slots=True)
class VoiceLint:
    passed: bool
    reasons: tuple[str, ...]

    def to_dict(self) -> dict[str, object]:
        return {"passed": self.passed, "reasons": list(self.reasons)}


def _sentence_words(text: str) -> list[int]:
    sentences = re.split(r"[.!?]+", text)
    return [len(sentence.split()) for sentence in sentences if sentence.strip()]


def lint_voice(text: str, samples: Sequence[str]) -> VoiceLint:
    if not samples or any(not sample.strip() for sample in samples):
        raise VoiceConfigError("NEEDS_CONFIG: approved brand voice samples are required")
    if not text.strip():
        return VoiceLint(False, ("empty_text",))
    sample_max = max(max(_sentence_words(sample), default=0) for sample in samples)
    text_max = max(_sentence_words(text), default=0)
    reasons: list[str] = []
    if text_max > sample_max * _MAX_SENTENCE_WORDS_FACTOR:
        reasons.append("sentence_too_long_for_approved_voice")
    if text.strip() != text.strip().lower() and text.isupper():
        reasons.append("all_caps")
    return VoiceLint(not reasons, tuple(reasons))


__all__ = ["VoiceConfigError", "VoiceLint", "lint_voice"]
