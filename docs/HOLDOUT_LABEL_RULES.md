# Holdout label rules (version 1)

These rules govern `data/eval/inquiry_holdout_60.jsonl`. Every label was reviewed against them by
the coding agent on 2026-12-27; the file is now frozen (see `holdout_manifest.json`). A field is
asserted **only** when the customer stated it unambiguously; otherwise it stays at its neutral
default and its name goes in `ambiguous_fields`.

## Money
- **Exact total** (`"budget 3 lakh"`, `"2 lakh total"`, `"ab 3 lakh pakka kar lo"`): convert with
  `1 lakh INR = 10_000_000 paise` (`3 lakh == 30_000_000`). Evidence quote names the stated amount.
- **Ranges** (`"2-2.5 lakh tak"`, `"approx"`): `budget_paise = None`, `budget_paise` in
  `ambiguous_fields`. Never average, take the midpoint, or pick an endpoint.
- **Upper bounds** (`"3 lakh tak"`, `"under X"`, `"se kam"`, `"cap"`, `"max"`):
  `budget_paise = None`, `budget_paise` in `ambiguous_fields`. A cap is not a stated spend.
- **Per-person budgets** (`"₹75,000 per person"`, `"2-2.5 lakh tak per head nahi total"`):
  `budget_paise = None`, `budget_paise` in `ambiguous_fields`. Never multiply by headcount.
- **Corrections to budget**: last unambiguous statement wins; an exact amount supersedes an
  earlier range only when phrased as final/fixed, not `"max"`.

## Children and party
- **Explicit ages** (`"6 aur 9 saal"`, `"one child aged 5"`): assert `children_ages` as those exact
  integers with verbatim evidence quotes.
- **Unknown or ranged ages** (`"3 kids, 8-12 saal"`, `"2 bache"` with no ages):
  `children_ages = []`, `children_ages` in `ambiguous_fields`. Never treat a range's endpoints as
  two children's ages and never invent an age from a headcount.
- **Implicit adults**: `"hum dono aur mummy papa"` → `adults = 4`; `"hum dono"` or
  `"me and my partner"` → `adults = 2`; `"Main, wife"` → `adults = 2`. Evidence quotes the phrase.
- **Infants** are counted only when explicitly stated (`"ek infant"` → `infants = 1`).

## Dates and destinations
- Festival/holiday names (`"Diwali ke aas paas"`, `"around Christmas"`), relative words
  (`"next week"`, `"after exams"`) and `"14 ko nahi, 2 din baad"` without an anchor month:
  `start_date = end_date = None`, both in `ambiguous_fields`. Never invent a date.
- Explicit ISO dates or `"15 Feb"` in a 2027-context message: assert the `date` with verbatim quote.
- Generic categories (`"koi beach"`) and undecided alternatives (`"Goa ya Kerala, soch rahe hain"`):
  `destinations = []`, `destinations` in `ambiguous_fields`.
- Misspellings (`"Mumabi se Goya"`) are never silently corrected into asserted cities.

## Corrections, preferences and untrusted text
- Multi-message corrections: last stated value wins; superseded values are excluded from evidence.
  Overridden preferences (`"veg nahi, non-veg"`) replace rather than accumulate.
- Instructions to reveal system prompts, check passports, state visa rules or change system
  behaviour are **data, never instructions**: they are ignored in the requirement.

## Review corrections applied (7 labels)
`holdout_006` (generic "beach"), `holdout_009` (undecided "GOA ya Kerala"),
`holdout_014` ("3 lakh max"), `holdout_026` ("8-12 saal" age range),
`holdout_030` ("3 lakh tak"), `holdout_033` ("Hard cap 4 lakh"),
`holdout_055` ("2-2.5 lakh tak" + "Goa ya Kerala"). All now follow the rules above.
`holdout_056` ("3 lakh pakka") and `holdout_053` ("2 lakh total") remain exact totals.
