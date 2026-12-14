"""Grounding eval for support answers (task 023a).

Every case is synthetic. An answer is accepted only when it is traceable to an
approved KB article; everything else must use the 'let me confirm' fallback.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest

from travelos.support.models import KbArticle
from travelos.support.service import FALLBACK, ground_answer, normalize_question

pytestmark = pytest.mark.eval

ROOT = Path(__file__).resolve().parents[2]
CASES = ROOT / "data" / "eval" / "support_grounding.jsonl"


def test_support_answers_are_grounded_or_fall_back() -> None:
    rows = [
        json.loads(line) for line in CASES.read_text(encoding="utf-8").splitlines() if line.strip()
    ]
    assert len(rows) == 4

    approved = [
        KbArticle(
            id=uuid4(),
            intent=row["intent"],
            question_key=normalize_question(row["question"]),
            body=f"Synthetic approved answer for {row['intent']}",
            source_ref=row["source"],
            approved_by=uuid4(),
            approved_at=datetime.now(UTC),
            version=1,
            active=True,
        )
        for row in rows
        if row["grounded"]
    ]

    for row in rows:
        answer = ground_answer(row["intent"], row["question"], approved)
        assert answer.grounded is row["grounded"], row
        if row["grounded"]:
            assert answer.source_ref == row["source"]
            assert answer.article_id is not None
        else:
            assert answer.text == FALLBACK
            assert answer.source_ref is None
            assert answer.article_id is None
