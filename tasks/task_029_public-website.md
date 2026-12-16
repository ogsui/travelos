# Task 029 — Public website & landing pages

Phase 4 · Depends on: 009, 027 · Requirements: SEO-1, CH-3

## Read first
- AGENTS.md
- docs/01_REQUIREMENTS.md
- docs/07_SECURITY_COMPLIANCE.md
- docs/09_CODING_STANDARDS.md

## Needs from owner
- Domain, logo, copy approvals.

## Scope
- Next.js site: home, destination pages, packages, inquiry form, WhatsApp click-to-chat, consent banner and privacy notice.
- UTM/referral capture to lead sources; analytics events; fast and SEO-friendly.

## Slices
| Slice | Scope | State |
|---|---|---|
| 029a | Public site shell (`web/site`): home, destination and package pages with synthetic placeholder copy, consent banner + privacy notice, WhatsApp click-to-chat, SEO metadata/sitemap/robots, axe + Playwright tests, consent-gated no-op analytics helper | delivered |
| 029b1 | Backend UTM/campaign/referrer/referral capture + migration, form-to-inquiry with attribution (test) | delivered |
| 029b2 | Site inquiry form, consent-gated analytics events, Lighthouse/a11y gate, CI job | not started |

## Acceptance criteria
- Form submissions create inquiries with attribution (test).
- Lighthouse >= 90 (performance, SEO, accessibility).
- No tracking before consent.

## Human gates / approvals
- Publish site changes A1.

## Finish
Tests first, `make check` green (+ `make eval` for LLM parts), docs updated, commit `task-029: ...`, write the report from AGENTS.md, then STOP.
