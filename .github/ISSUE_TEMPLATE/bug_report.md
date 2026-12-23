---
name: Bug report
about: Report a reproducible problem with synthetic data
title: "bug: "
labels: ["bug"]
assignees: []
---

## Summary
A clear, one-sentence description of the problem.

## Steps to reproduce
1. Mode (`MODE=test|shadow`) and command/UI path.
2. Synthetic fixture or minimal reproduction (never real customer data or credentials).
3. Expected result.
4. Actual result (include error codes and redacted logs only).

## Environment
- OS / Python / Node versions:
- Commit or version:

## Safety impact
Could this affect money calculations, approvals, consent, encryption, shadow-mode isolation or
outbound sending? If yes, report it privately per `SECURITY.md` instead of posting details here.

## Checks run
- [ ] `ruff check .` / `ruff format --check .` / `mypy src` / `pytest -q`
- [ ] Relevant `npm run ...` web checks
