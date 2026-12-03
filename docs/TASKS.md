# Tasks and progress

Presentation **7 Dec 2026**. Final submission **18 Dec 2026**. Update this file after every milestone with **actual** results.

## Milestone plan

| Milestone | Scope | Status |
|---|---|---|
| M1 | Docs, Flask foundation, secure baseline, Tabler + AURA design system, public pages, auth interfaces, dev preview, CSP spike, smoke tests | ✅ **Complete, awaiting review** (3 Dec) |
| M2 | Server-side sessions, registration, email confirmation (outbox/SMTP), login/logout, password reset/change, atomic tokens, auth-state MACs, rate limits | ⏳ Not started |
| M3 | Models, `access.py`, `records.py`, patient + clinical entry CRUD with required inputs, canonical/HMAC versions, audit chain, checkpoints, reconciliation, startup verification, lockdown, `verify`/`checkpoint-digest` CLI | ⏳ |
| M4 | Secure image upload + manifest, basic Sentinel view, patient workspace, full P0 security suite | ⏳ |
| M5 (P1) | AI provider layer (Fake/OpenAI), briefing → drafts/approval → curated Q&A, timeline, trend charts, completeness checks | ⏳ |
| P2 | Command palette, version comparison, MFA, refinements | ⏳ |
| — | SUS evaluation (external, 6 Dec) | ⏳ |

**Deferral ladder if P0 slips** (apply in order; never cut security controls of shipped features):
1. Drop P2.
2. Drop P1 visualisations and completeness checks.
3. Reduce AI to a briefing only.
4. Drop the interactive timeline.
5. Collapse entry types to vitals, medications, allergies and notes.
6. Design pass reduced to tokens + shell.

## Milestone 1 — actual results (3 Dec 2026)

### Done
- [x] Documentation: AGENTS.md (authoritative), README, PRD, ARCHITECTURE, SECURITY (incl. auth-state tampering, replay vs HMAC, whole-set rollback + external digest), DATABASE, DESIGN, AI (incl. concurrency-safe budget reservation; provider alerts ≠ hard limits), TESTING, TASKS. CLAUDE.md preserved unchanged (already references AGENTS.md).
- [x] App factory with three configs. `AURA_ENV` defaults to **assessment**. Fails closed on an unknown env, dev preview/debug/external AI in assessment, or disabled CSRF.
- [x] Four-key loading from `AURA_KEY_DIR`. Startup refuses missing, malformed or duplicate keys. `python -m app.cli init-keys` refuses over existing keys, a database or checkpoints. No automatic key generation anywhere.
- [x] Baseline security headers + strict CSP on every response. Global CSRF on POST/PUT/PATCH/DELETE. Deny-by-default endpoint guard. Generic error pages. Waitress entry point bound to loopback.
- [x] Pinned `requirements.txt` / `requirements-dev.txt`. `pip-audit`: no known vulnerabilities. `.env.example` without secrets. `.gitignore` extended and test-verified.
- [x] Vendored, pinned assets with licences and a SHA-256 manifest: Tabler 1.8.1, Tabler Icons 3.55.0 (56-icon sprite), Chart.js 4.6.2, Flatpickr 4.6.13, Inter 5.3.0 (latin + latin-ext). npm registry integrity hashes were verified at download.
- [x] AURA design system (`aura.css`): zinc/emerald tokens, light/dark/system themes, Inter, shell, components and states.
- [x] Layouts (base, public, app) and Jinja component macros (icon, page header, button, card, field, select, password with length meter, checkbox, alert, empty state, skeleton, pill, theme switch, dialog, preview banner).
- [x] Public pages: Home, About EHR, About AURA. Auth interfaces: Login, Register, Forgot password (GET-only, submit disabled and labelled).
- [x] Development-only preview (`/dev/preview/*`): Overview, Patients, Clinical records, Appointments, Intelligence, Sentinel, Settings, plus a CSP spike page. Not registered in testing or assessment.
- [x] Tests: **178 passed**, coverage 98% (`app/`).
- [x] Browser verification in headless Chromium against Waitress (development config):
  - 0 console errors on all 14 pages (only the expected 404 on a missing URL)
  - all requests to 127.0.0.1
  - CSP spike: dropdown, tooltip, popover, toast, collapse, modal (focus trap, Escape, focus return), offcanvas, tabs, accordion, Flatpickr (selected 2026-12-01) and Chart.js all work, with **0 unexpected CSP violations**
  - enforcement self-test: inline script and inline style **blocked**
  - themes switch and persist across reloads
  - sidebar collapses to a 64 px rail on desktop and becomes an off-canvas drawer on mobile (Escape and focus return work)
  - no horizontal overflow at 375 / 768 / 1280 px (after a fix)

### Open items / decisions for review
- `img-src 'self' data:`: required by Tabler's CSS (36 `data:` SVG form-control icons). Scripts and styles stay `'self'`. Needs approval (the alternative is maintaining 36 overrides).
- "Appointments" preview section: **not in the approved scope**. It is shown only as a labelled placeholder.
- Test access model (loopback vs LAN) is still undecided.
- Team member names are needed for the About page.
