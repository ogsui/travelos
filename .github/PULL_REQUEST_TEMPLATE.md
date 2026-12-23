## Summary
What changed, which task/slice does it implement, and why?

## Decisions made
List non-obvious choices and alternatives considered (also record in `docs/DECISIONS.md`).

## Verification
- [ ] Tests written first and passing (`make check` / `pytest -q`, `ruff`, `mypy src`)
- [ ] Eval gates (`make eval`) where LLM components changed
- [ ] Web checks (`make web-check`, `make web-e2e`, `make web-e2e-flows`) where web changed
- [ ] Docs and READMEs updated
- [ ] `python -m travelos.security.scan` clean; no secrets, `.env` or real customer data

## Safety review
- [ ] No unapproved changes to money, tax, margins, cancellation policy, consent or retention
- [ ] No LOCKED action weakened; approval matrix unchanged unless owner-approved
- [ ] New outbound capability (if any) has an OFF-by-default kill switch and human gate
- [ ] `MODE=test` / `MODE=shadow` still send nothing

## Human review needed
Call out anything uncertain or requiring owner/accountant/counsel sign-off.

Fixes #
