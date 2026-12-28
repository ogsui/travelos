"""Deterministic 240-case synthetic inquiry smoke set.

This is a *smoke test* for eval plumbing, not a stress set and not a holdout.
All labels are generated from templates with obviously synthetic values; real
parsing accuracy comes from the hand-written 60-case holdout
(``data/eval/inquiry_holdout_60.jsonl``) run in provider mode.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
from datetime import date
from pathlib import Path
from typing import Any

from travelos.inquiry.requirement import Requirement

SMOKE_COUNT = 240
CATEGORY_COUNT = 40
DEFAULT_SEED = 20261227
DEFAULT_OUTPUT = Path("data/eval/inquiry_smoke_240.jsonl")
LAKH_IN_PAISE = 10_000_000  # 1 lakh INR = 100,000 rupees = 10,000,000 paise

_DESTINATIONS = ("Goa", "Jaipur", "Kerala", "Udaipur", "Shimla", "Andaman")
_ORIGINS = ("Mumbai", "Delhi", "Bengaluru", "Hyderabad", "Chennai")
_DATES = ("2027-02-10", "2027-03-14", "2027-04-05")


def _build_case(
    index: int,
    category: str,
    message: str,
    fields: dict[str, Any],
    evidence: dict[str, tuple[str, ...]],
    *,
    language: str = "en",
    channel: str = "whatsapp",
    ambiguous: tuple[str, ...] = (),
    notes: str = "",
) -> dict[str, Any]:
    requirement = Requirement(**fields)
    asserted = set(requirement.asserted_fields())
    if set(evidence) != asserted:
        raise ValueError(f"{category}: evidence {sorted(evidence)} != asserted {sorted(asserted)}")
    for field, quotes in evidence.items():
        for quote in quotes:
            if quote not in message:
                raise ValueError(f"{category}: quote {quote!r} for {field} not in message")
    return {
        "id": f"smoke_{category}_{index + 1:03d}",
        "category": category,
        "language": language,
        "channel": channel,
        "message": message,
        "gold_requirement": requirement.to_json(),
        "evidence": {key: list(quotes) for key, quotes in evidence.items()},
        "ambiguous_fields": list(ambiguous),
        "notes": notes,
        "synthetic": True,
    }


def build_smoke_cases(*, seed: int = DEFAULT_SEED) -> list[dict[str, Any]]:
    """Return 240 deterministic, obviously synthetic smoke cases."""

    rng = random.Random(seed)
    cases: list[dict[str, Any]] = []
    index = 0
    for position in range(CATEGORY_COUNT):
        origin, dest = rng.choice(_ORIGINS), rng.choice(_DESTINATIONS)
        when, adults, budget = rng.choice(_DATES), rng.randint(1, 6), rng.randint(1, 5)
        base_fields: dict[str, Any] = {
            "trip_type": "flight",
            "origin_city": origin,
            "destinations": [dest],
            "start_date": date.fromisoformat(when),
            "adults": adults,
        }
        base_evidence: dict[str, tuple[str, ...]] = {
            "trip_type": ("flight",),
            "origin_city": (origin,),
            "destinations": (dest,),
            "start_date": (when,),
            "adults": (f"{adults} adults",),
        }
        ambiguous: tuple[str, ...] = ()
        if position == 0:
            high = budget + 1
            message = (
                f"Hi bhai, {origin} se {dest} {when} ko flight chahiye, "
                f"{adults} adults, budget {budget}-{high} lakh tak."
            )
            base_fields["budget_paise"] = high * LAKH_IN_PAISE
            base_evidence["budget_paise"] = (f"{budget}-{high} lakh tak",)
            notes = "Synthetic Hinglish range budget uses upper bound."
        elif position == 1:
            message = (
                f"Hi bhai, {origin} se {dest} {when} ko flight chahiye, "
                f"{adults} adults, budget {budget} lakh max."
            )
            base_fields["budget_paise"] = budget * LAKH_IN_PAISE
            base_evidence["budget_paise"] = (f"{budget} lakh max",)
            notes = "Synthetic Hinglish cap budget uses upper bound."
        elif position == 2:
            message = (
                f"Hi bhai, {origin} se {dest} {when} ko flight chahiye, "
                f"{adults} adults, budget {budget} lakh per person."
            )
            ambiguous = ("budget_paise",)
            notes = "Per-person budget stays null and ambiguous."
        else:
            message = (
                f"Hi bhai, {origin} se {dest} {when} ko flight chahiye, "
                f"{adults} adults, budget {budget} lakh."
            )
            base_fields["budget_paise"] = budget * LAKH_IN_PAISE
            base_evidence["budget_paise"] = (f"{budget} lakh",)
            notes = "Synthetic Hinglish with explicit fields and colloquial phrasing."
        cases.append(
            _build_case(
                index,
                "hinglish_mixed",
                message,
                base_fields,
                base_evidence,
                language="hinglish",
                ambiguous=ambiguous,
                notes=notes,
            )
        )
        index += 1

    for _ in range(CATEGORY_COUNT):
        dest, adults, flex = rng.choice(_DESTINATIONS), rng.randint(1, 5), rng.choice((2, 3, 5, 7))
        message = (
            f"We are flexible by {flex} days, planning a package to {dest} "
            f"for {adults} adults next month (dates not fixed yet)."
        )
        cases.append(
            _build_case(
                index,
                "vague_dates",
                message,
                {
                    "trip_type": "package",
                    "destinations": [dest],
                    "adults": adults,
                    "date_flexibility_days": flex,
                },
                {
                    "trip_type": ("package",),
                    "destinations": (dest,),
                    "adults": (f"{adults} adults",),
                    "date_flexibility_days": (f"{flex} days",),
                },
                ambiguous=("start_date", "end_date"),
                notes="Synthetic vague dates; no date is invented in gold.",
            )
        )
        index += 1

    for _ in range(CATEGORY_COUNT):
        old, new = rng.sample(_DESTINATIONS, 2)
        when, adults = rng.choice(_DATES), rng.randint(1, 6)
        message = (
            f"Pehle {old} plan tha, but change karke ab {new} {when} ko "
            f"{adults} adults ke liye flight chahiye."
        )
        cases.append(
            _build_case(
                index,
                "changed_plans",
                message,
                {
                    "trip_type": "flight",
                    "destinations": [new],
                    "start_date": date.fromisoformat(when),
                    "adults": adults,
                },
                {
                    "trip_type": ("flight",),
                    "destinations": (new,),
                    "start_date": (when,),
                    "adults": (f"{adults} adults",),
                },
                language="hinglish",
                notes="Synthetic changed plan: last stated destination wins.",
            )
        )
        index += 1

    for _ in range(CATEGORY_COUNT):
        dest, when = rng.choice(_DESTINATIONS), rng.choice(_DATES)
        adults, age1, age2, infants, rooms = (
            rng.randint(2, 5),
            rng.randint(3, 12),
            rng.randint(3, 12),
            1,
            2,
        )
        message = (
            f"Synthetic family package: {adults} adults, kids {age1} aur {age2} saal, "
            f"{infants} infant, {rooms} rooms, {dest} {when}."
        )
        cases.append(
            _build_case(
                index,
                "ambiguous_party",
                message,
                {
                    "trip_type": "package",
                    "adults": adults,
                    "children_ages": [age1, age2],
                    "infants": infants,
                    "rooms": rooms,
                    "destinations": [dest],
                    "start_date": date.fromisoformat(when),
                },
                {
                    "trip_type": ("package",),
                    "adults": (f"{adults} adults",),
                    "children_ages": (f"{age1} aur {age2} saal",),
                    "infants": (f"{infants} infant",),
                    "rooms": (f"{rooms} rooms",),
                    "destinations": (dest,),
                    "start_date": (when,),
                },
                language="hinglish",
                notes="Synthetic family composition with an infant.",
            )
        )
        index += 1

    for _ in range(CATEGORY_COUNT):
        origin, dest, when = rng.choice(_ORIGINS), rng.choice(_DESTINATIONS), rng.choice(_DATES)
        adults, budget = rng.randint(1, 4), rng.randint(2, 6)
        message = (
            f"Need a package {origin} to {dest} on {when} for {adults} adults, "
            f"{budget} lakh budget, veg food, window seat, direct flight."
        )
        cases.append(
            _build_case(
                index,
                "preferences_and_budget",
                message,
                {
                    "trip_type": "package",
                    "origin_city": origin,
                    "destinations": [dest],
                    "start_date": date.fromisoformat(when),
                    "adults": adults,
                    "budget_paise": budget * LAKH_IN_PAISE,
                    "preferences": ["veg food", "window seat", "direct flight"],
                },
                {
                    "trip_type": ("package",),
                    "origin_city": (origin,),
                    "destinations": (dest,),
                    "start_date": (when,),
                    "adults": (f"{adults} adults",),
                    "budget_paise": (f"{budget} lakh",),
                    "preferences": ("veg food", "window seat", "direct flight"),
                },
                notes="Synthetic preference tags and budget.",
            )
        )
        index += 1

    for _ in range(CATEGORY_COUNT):
        origin, dest, when = rng.choice(_ORIGINS), rng.choice(_DESTINATIONS), rng.choice(_DATES)
        adults = rng.randint(1, 5)
        message = (
            f"Namaste! Mujhe {origin} se {dest} {when} ko {adults} adults ke liye "
            "flight ticket chahiye. Contact synthetic@example.test ya +919000000001. Urgent hai."
        )
        cases.append(
            _build_case(
                index,
                "mixed_contact_urgency",
                message,
                {
                    "trip_type": "flight",
                    "origin_city": origin,
                    "destinations": [dest],
                    "start_date": date.fromisoformat(when),
                    "adults": adults,
                    "urgency": "high",
                },
                {
                    "trip_type": ("flight ticket",),
                    "origin_city": (origin,),
                    "destinations": (dest,),
                    "start_date": (when,),
                    "adults": (f"{adults} adults",),
                    "urgency": ("Urgent",),
                },
                language="hinglish",
                channel="web_form",
                notes="Synthetic contact values must be redacted in prompts and audit logs.",
            )
        )
        index += 1

    assert len(cases) == SMOKE_COUNT
    return cases


def render_smoke_jsonl(cases: list[dict[str, Any]]) -> str:
    return "".join(json.dumps(case, ensure_ascii=False, sort_keys=True) + "\n" for case in cases)


def build_manifest(cases: list[dict[str, Any]], file_hash: str) -> dict[str, Any]:
    return {
        "version": 2,
        "kind": "smoke_test",
        "rules_version": 2,
        "seed": DEFAULT_SEED,
        "synthetic": True,
        "human_validated": False,
        "note": (
            "Template-generated smoke test for eval plumbing only; not a stress set, "
            "not a holdout, and not human-validated real Hinglish. Range/cap budgets use "
            "the upper bound; per-person budgets stay null and ambiguous. Use "
            "data/eval/inquiry_holdout_60.jsonl for provider-mode accuracy."
        ),
        "case_count": len(cases),
        "file_sha256": file_hash,
        "categories": sorted({case["category"] for case in cases}),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--check", action="store_true", help="Fail if the smoke set is stale")
    args = parser.parse_args(argv)

    text = render_smoke_jsonl(build_smoke_cases())
    if args.check:
        existing = args.output.read_text(encoding="utf-8") if args.output.is_file() else None
        if existing != text:
            print(
                f"Smoke set is stale or missing: run `travelos smoke-set` to update {args.output}"
            )
            return 1
        print(f"Smoke set is current: {args.output}")
        return 0

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(text, encoding="utf-8")
    manifest_path = args.output.parent / "results" / "smoke_set_manifest.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest = build_manifest(build_smoke_cases(), hashlib.sha256(text.encode("utf-8")).hexdigest())
    manifest_path.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(f"Wrote {args.output} ({manifest['case_count']} cases) and {manifest_path}")
    return 0


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    raise SystemExit(main())
