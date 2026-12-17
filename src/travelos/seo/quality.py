"""Pure uniqueness and quality gates for SEO pages (no LLM, no network)."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

_VERIFIED_KINDS = frozenset({"official", "supplier", "kb", "owner"})
_STAFF_VERIFIED = frozenset({"visa", "legal"})
_KINDS = frozenset({*_STAFF_VERIFIED, "destination_guide", "faq", "other"})
_WORD = re.compile(r"[a-z0-9]+")


@dataclass(frozen=True, slots=True)
class QualityResult:
    passed: bool
    reasons: tuple[str, ...]
    near_duplicate_of: str | None = None

    def as_dict(self) -> dict[str, object]:
        return {
            "passed": self.passed,
            "reasons": list(self.reasons),
            "near_duplicate_of": self.near_duplicate_of,
        }


def tokens(text: str) -> frozenset[str]:
    return frozenset(_WORD.findall(text.lower()))


def similarity(left: str, right: str) -> float:
    """Deterministic word-overlap (Jaccard) score in [0, 1]."""

    a, b = tokens(left), tokens(right)
    if not a and not b:
        return 0.0
    return len(a & b) / len(a | b)


def requires_staff_verification(kind: str) -> bool:
    if kind not in _KINDS:
        raise ValueError(f"unknown SEO page kind: {kind!r}")
    return kind in _STAFF_VERIFIED


def valid_source_kind(kind: str) -> bool:
    return kind in _VERIFIED_KINDS


def check_quality(
    *,
    body: str,
    sources: Sequence[str],
    threshold: float,
    min_words: int,
    candidates: Mapping[str, str],
) -> QualityResult:
    """Check sources, length and near-duplicates; all policy values are supplied."""

    if not 0 < threshold <= 1:
        raise ValueError("threshold must be in (0, 1]")
    if min_words < 1:
        raise ValueError("min_words must be positive")
    reasons: list[str] = []
    if not sources or any(not ref.strip() for ref in sources):
        reasons.append("no_sources")
    if len(body.split()) < min_words:
        reasons.append("too_short")
    duplicate: str | None = None
    best = 0.0
    for key, text in candidates.items():
        score = similarity(body, text)
        if score > best:
            best, duplicate = score, key
    near = threshold <= best
    if near:
        reasons.append("near_duplicate")
    else:
        duplicate = None
    return QualityResult(not reasons, tuple(reasons), duplicate)
