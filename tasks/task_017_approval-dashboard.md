# Task 017 — Approval & inbox dashboard (mobile-first)

Phase 2 · Depends on: 003, 005, 016 · Requirements: APR-2, APR-3

## Read first
- AGENTS.md
- docs/05_APPROVAL_MATRIX.md
- docs/09_CODING_STANDARDS.md

## Needs from owner
- Nothing.

## Scope
- Next.js dashboard: approval queue, review screen (original message vs extraction, uncertain fields highlighted, price breakdown with cost/margin/taxes, fare rules, revision diff), edit-in-place, approve/reject with reason, ask-customer action.
- Inbox/conversation view with drafts; human task list; kill-switch panel (owner).
- Role-aware UI; server-side authorization; works on phone.

## Slices
Owner-approved 5-slice split (one commit each, full verification each time).

| Slice | Scope | State |
|---|---|---|
| 017a | Server-side cookie auth + MFA sign-in, server-only API client, role-aware mobile-first shell, ESLint/Vitest/Playwright harness, `dashboard` CI job | delivered |
| 017b | Human-tasks read API + approval queue screen | delivered |
| 017c1 | Approval subject read API (`GET /approvals/{id}/subject`): stored quote, pricing, diff, itinerary/fare rules, extraction vs original message | delivered |
| 017c2 | Review screen at `/approvals/[id]` with approve/reject and reason; edit deferred to 017d | delivered |
| 017d1 | Draft read + guarded edit API (`GET /drafts`, `PATCH /drafts/{id}`, conversation timeline filter) | delivered |
| 017d2 | Inbox screen with conversation view and edit-in-place drafts | delivered |
| 017e1 | Owner kill-switch panel + axe accessibility gate and Lighthouse measurement | delivered |
| 017e2 | Full approve/edit/reject/escalate e2e with a committed mock API | delivered |

## Acceptance criteria
- Playwright e2e: approve, edit, reject, escalate.
- Unauthorized roles cannot see/act (tests).
- Lighthouse accessibility >= 90 on core screens.

## Human gates / approvals
- This is the approval surface.

## Finish
Tests first, `make check` green (+ `make eval` for LLM parts), docs updated, one commit per approved slice (`task-017a` … `task-017e2`), write the report from AGENTS.md, then STOP. All slices are delivered. "Edit" in the acceptance criteria was resolved as draft editing (017d2/017e2); escalation is verified as the effect of the automatic timer (017e2), with the timer rules themselves covered by Python integration tests.
