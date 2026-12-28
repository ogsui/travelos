# Independent holdout authoring brief

Task for an independent reviewer who has **not seen the parser prompt or these label rules**:
write 10–20 replacement synthetic messages (and their gold labels) for
`data/eval/inquiry_holdout_60.jsonl`. This step is **not yet done**; until it is,
`holdout_manifest.json` records `independent_authorship: false` and `human_validated: false`.

## What to write
- Obviously fake travellers and contact values (`@example.test`, `+919000000001`).
- Natural, messy Hinglish and English mixed with vague timing (festivals, "next week"),
  budgets with ranges/caps/per-person phrasing, implicit family groups, corrections sent across
  several messages, typos and incomplete requests.
- Gold labels follow `docs/HOLDOUT_LABEL_RULES.md` version 2 and `prompts/inquiry_parser.md`:
  ranges and caps use the stated upper bound, per-person budgets stay null and listed in
  `ambiguous_fields`, and ambiguous fields are marked. Do not guess dates, average budget ranges,
  multiply per-person budgets or invent children's ages.

## How to hand off
Give the finished JSONL lines to the maintainer. The maintainer runs
`travelos holdout-set --check` and `pytest` before updating the frozen manifest and hash.
Never tune prompts on holdout cases; replacements must be committed as a new frozen version with
a new `file_sha256`, not appended silently.
