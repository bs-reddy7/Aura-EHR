# Tasks and progress

Presentation **7 Dec 2026**. Final submission **18 Dec 2026**. Update this file after every milestone with **actual** results.

## Milestone plan

| Milestone | Scope | Status |
|---|---|---|
| M1 | Docs, Flask foundation, secure baseline, Tabler + AURA design system, public pages, auth interfaces, dev preview, CSP spike, smoke tests | ✅ Approved, committed `083581b` (3 Dec) |
| M2 | Database foundation, registration, email confirmation (outbox/SMTP), login/logout, server-side sessions, password reset/change, profile, atomic tokens, auth-state integrity, shared audit chain + checkpoints + verification, `init-db`/`verify`/`checkpoint-digest` CLI | ✅ Approved and committed `e27915d` |
| M3 | Clinical models, `access.py`, `records.py`, patient + clinical entry CRUD with required inputs, signed record versions + tombstones, record reconciliation, verify-before-disclose (reusing the M2 audit/checkpoint/verification infrastructure) | ✅ Approved and committed `f3efb74` |
| M4 | Secure image upload + manifest, basic Sentinel view, patient workspace, full P0 security suite | ✅ Approved and committed `dbbc775` |
| M5 (P1) | AI provider layer (Fake/OpenAI), briefing → drafts/approval → curated Q&A, completeness checks | ✅ Approved and committed `fbae8aa` |
| M6 | Clinical timeline, vital trends (Chart.js), verified physician dashboard | ✅ Implemented 3 Dec (uncommitted); awaiting review |
| P2 | Command palette, version comparison, MFA, refinements | ⏳ |
| — | SUS evaluation (external, 6 Dec) | ⏳ |

## Release decision (3 Dec 2026)

After the 7 Dec presentation, a separate security-assessment release removes **AURA Intelligence entirely** (OpenAI adapter, SDK, routes, drafts, configuration, credentials). The deterministic completeness checks (`app/services/quality.py`) remain. The checklist is in `docs/AI.md` ("Release strategy"). Not implemented yet.

## Milestone 6 — actual results (3 Dec 2026)

No schema change (still **6**) and no new dependency.

### Done
- [x] `access.patient_overview()`: a single verified, owner-scoped snapshot per patient (patient chain, every entry chain, image manifests and bytes, signed creation/modification times, withheld and missing counts).
- [x] **Clinical timeline** (`/patients/<id>/timeline`): registration, vitals, medications, allergies, conditions, encounters, notes and images. Newest first by clinical date; registration and images use their record date, labelled "recorded". Created and last-modified record timestamps are shown separately. Type checkboxes, date range, 25 per page, links to the source records. Kept separate from the security audit history. Withheld or missing records produce an "Incomplete history" warning, never a misleading empty state.
- [x] **Vital trends** (`/patients/<id>/vitals`): six Chart.js charts (BP systolic/diastolic, heart rate, temperature, weight, height, SpO₂) with units. Chronological order; null gaps for missing values (never zero); straight segments (smoothing removed from `static/js/charts.js`); date range; at most 200 most recent measurements; per-chart empty states; accessible table. Data passes through a `<script type="application/json">` block (CSP unchanged). No interpretation.
- [x] **Dashboard**: placeholder cards replaced with verified counts (active patients, entries, images), integrity status, Sentinel link, recent clinical activity, recent registrations, completeness gaps, and integrity and lockdown alerts. No Intelligence dependency (tested in a subprocess).
- [x] All-routes sweep extended to 49 anonymous route×method pairs and 34 cross-doctor pairs.
- [x] Tests: **607 passed** (585 + 22 in `test_m6_views.py`), coverage **93%** (`clinical_views`, `dashboard`, `quality` 100%, `access` 98%). `pip-audit`: no known vulnerabilities. `pip check`: OK. `git diff --check`: clean.
- [x] Browser smoke test (headless Chromium, throwaway installation):
  - **Dashboard:** 5 / 27 / 0, integrity verified, 8 activity rows, 4 patients with gaps; links to patient, records and Sentinel work.
  - **Timeline:** 11 items, newest first; filtering to type=vital from 2026-06-01 → 2 items.
  - **Vital trends:** all six charts rendered; tooltip shows "Systolic 139, Diastolic 88"; the legend toggle hides diastolic; temperature and height show single points; the table has 3 rows.
  - **Tampering:** after modifying a vital under the running server, the timeline and charts excluded it with the incomplete warning, and the dashboard showed the integrity alert with entries 26.
  - No console errors.

### Limitations
- The x-axis is categorical (one tick per measurement date, not proportional in time), because no Chart.js date adapter is vendored. This is stated on the page.
- Dashboard activity, registrations and completeness cover the 50 most recently created patients; counts and integrity cover all of them. Each dashboard view runs a full verification of the doctor's records (fine at prototype scale).
- Images and registration have no clinical date, so they are placed on the timeline by their record date (labelled).
- Not done: dark-mode, mobile and keyboard checks of the new pages.

## Milestone 5 — actual results (3 Dec 2026)

Schema version **6** (adds `ai_drafts`, `ai_budget`); fresh installation required. New dependency: **openai 3.63.0** plus its pinned closure (anyio, annotated-types, h11, httpcore2, httpx2, jiter, pydantic, pydantic_core, sniffio, truststore, typing-inspection). `pip-audit`: no known vulnerabilities; `pip check`: OK.

### Done
- [x] Provider interface: FakeProvider (default, deterministic, labelled "not AI"), OpenAIProvider (official SDK, fixed endpoint, model allowlist, strict JSON schema, no tools), LocalProvider placeholder.
- [x] Privacy and security gateway: session, provider from config, parameter validation, rate limits, verified owner-scoped context, external eligibility, minimization, size limits, budget, circuit breaker, timeout, schema and citation validation, audit.
- [x] Pinned curated dataset (`DATASET_SHA256`) and a signed, CLI-only curated marker on every seeded version; browser edits reset provenance and lose eligibility.
- [x] Patient briefing (vertical slice), curated Q&A (6 questions; free text local only), documentation drafts (encounter summary / progress note) with edit, reject, 24 h expiry and approval into a signed `ai-assisted` clinical note through the existing write path.
- [x] Deterministic completeness checks.
- [x] Intelligence workspace per patient, drafts overview, Sentinel draft counts and intelligence activity.
- [x] Tests: **583 passed** (516 pre-existing + 67 new: 54 in `test_m5_intelligence.py` plus sweep cases), coverage **93%** (`services/ai/*` 94-100%). `git diff --check` clean.
- [x] Browser smoke test (FakeProvider, throwaway installation): seed → patient → Intelligence (demo provider status, no gaps for the curated patient) → briefing (9 cited items across 5 sections, demo banner, disclaimer, source link opens the entry) → curated "latest BP" answered with citation → free-text question answered "not in record" → encounter-summary draft (7 sources) → title edit → approval refused without confirmation → approved → AI-assisted note with pill → draft "approved" → Sentinel verified (1 draft) → drafts overview. No console errors except the intended 400.

### Release strategy (project decision, 3 Dec 2026)
- Live OpenAI inference is **temporary**, for the 7 Dec presentation only, with curated fictional records on a separate development installation. External inference stays disabled by default and is refused by the assessment configuration.
- **After the presentation:** create a separate security-assessment release that removes the OpenAI adapter, the SDK and its transitive pins, the external-inference paths, credentials and configuration (checklist in `docs/AI.md`, "Release strategy").
- **Decision pending (project lead):** keep FakeProvider-only Intelligence (option A) or remove Intelligence entirely (option B).
- **Isolation done now:** the adapter moved to `services/ai/openai_provider.py` (lazy import only when configured); completeness checks moved to `services/quality.py`; a regression test proves the default app loads neither the adapter nor the SDK.
- **Tests after this change: 585 passed.**

### Deviations / decisions for review
- **No paid OpenAI call was made.** The adapter is verified against a recording fake of the SDK; live compatibility of the allowlisted models (`gpt-5-mini`, `gpt-5-nano`, `gpt-5`) with Chat Completions strict JSON schema must be confirmed by the operator before a demo.
- **Model allowlist** chosen from current documentation; `gpt-4.1-mini` was avoided because it is scheduled for shutdown in January 2027.
- **Budget in estimated micro-USD** from a configurable conservative price, not real billing.
- **Seeded records keep the doctor as signed author;** curated status is the signed marker, not a separate system identity (AI.md previously described a "system author").
- **Web edits now set provenance to `user`** (patients and entries); previously provenance was unchanged on edit.
- **Generation is a full-page POST** without a JavaScript loading indicator.
- **Timeline and trend charts** (also listed under M5/P1) were not implemented; this milestone prioritized the AI features as instructed.
- Not done: dark-mode, mobile and keyboard checks of the new pages; a red-team prompt-injection evaluation against a real model.

## Milestone 4 — actual results (3 Dec 2026)

Schema version **5** (adds `patient_images`); fresh installation required, no migration. New dependency: **Pillow 13.0.0** (pinned; no transitive dependencies; `pip-audit`: no known vulnerabilities). New setting: `AURA_UPLOAD_DIR`.

### Done
- [x] Medical images: upload to an owned patient, gallery on the patient page, verified display route, metadata page, caption editing (409 on stale), signed tombstone deletion, authenticated history. Random UUID public IDs and random server storage names; patient and owner come only from the verified URL scope.
- [x] Sanitization (`services/images.py`): JPEG/PNG by magic bytes, 5 MB, ≤ 8192 px per side and ≤ 16.7 MP checked from the header before decoding, bomb warnings as errors, single frame, verify + full decode, EXIF orientation applied, all metadata dropped by rebuilding the image from pixels, re-encode, ≤ 12 MB output.
- [x] Private storage under `AURA_UPLOAD_DIR` (refused inside `app/`), staged upload → rename inside the transaction → commit → checkpoint; failure matrix documented in ARCHITECTURE.md; files never deleted by the application; operator `image-orphans [--quarantine]`.
- [x] Signed image manifests in the shared version chain; verified (including SHA-256 of the bytes) before every disclosure or change and at startup / `verify`; missing-record detection generalized to `rt.record_links` (patients, entries, images, with owner).
- [x] AURA Sentinel: live doctor-scoped verification (counts by type: verified, deleted, withheld, missing; problem list by ID and reason only), lockdown status and last installation verification time, manual "Verify my records now" (CSRF, rate-limited, audited `RECORDS_VERIFIED`, never repairs), filterable and paginated MAC-verified activity limited to the doctor's own and actor-less events about their account or authenticated records.
- [x] CLI seeder review: operator context ignored inside any HTTP request (tests cover query, headers, cookies, form fields); every clinical audit event now records `channel` (`web` / `operator-cli`), shown in Sentinel.
- [x] All-routes authorization sweep (M1-M4): every protected endpoint classified; anonymous denial on all 38 route×method pairs; cross-doctor 404 with no data change on all 24 owner-scoped pairs; self-scoped pages leak no other doctor's identifiers.
- [x] Tests: **516 passed** (438 pre-existing + 78 new: `test_m4_images.py` 48, `test_m4_sentinel.py` 15, `test_m4_route_sweep.py` 4, plus parametrized cases), application coverage **93%**. `pip-audit`: no known vulnerabilities. `pip check` OK. `git diff --check` clean.
- [x] Browser smoke test (headless Chromium, Waitress, development config, throwaway installation): register → confirm → seed → login → patient → upload JPEG with EXIF → image renders (480×360) → served with `image/jpeg`, `nosniff`, `no-store, private`, inline generic filename, EXIF maker string absent → gallery → caption edit → 2-version history → Sentinel all verified (5/27+1/1) → manual verification recorded → stored file modified on disk → file route 404, patient page integrity alert with empty gallery, Sentinel "failed" with the image ID → second image deleted (file 404, tombstone in history, both files retained). No console errors apart from the intentional 404.

### Deviations / decisions for review
- **No separate `integrity_incidents` table:** incidents are authenticated `INTEGRITY_FAILURE` audit events, which Sentinel reads. This avoids an unauthenticated side table.
- **"Staged upload" design** was not specified in the docs; the implemented design and its failure matrix are in ARCHITECTURE.md.
- **Image metadata lives only in the signed manifest** (as planned in DATABASE.md); the row holds identity, binding, storage name and tombstone.
- **Full-file hashing on every view** (gallery, detail, file, Sentinel, startup) is simple and safe but adds I/O; acceptable at prototype scale.
- **Images are not re-verified between the gallery check and the browser's later `<img>` request;** the file route re-verifies independently, so a tampered file is never served.
- **Clinical audit events now include `details.channel`** (`web` / `operator-cli`); patient events previously had empty details.
- **Unrestricted host access** (reading `AURA_KEY_DIR`) and simultaneous rollback of database, checkpoints and upload store remain outside the protection boundary.
- Not done: dark-mode, mobile and keyboard checks of the new pages; the sidebar "Clinical records — M3" placeholder is left for the frontend team.

## Milestone 3 — actual results (3 Dec 2026)

Patient slice by Codex (preserved), clinical entries, seeding and the M3 suite completed in this session. Schema version **4** (adds `clinical_entries`); a separate fresh installation is required, no migration.

### Done
- [x] Patient CRUD, search, tombstones, history, 409 on stale edits (Codex slice, unchanged behaviour; its verifier was generalized into the shared `records._verify_chain`).
- [x] `clinical_entries` with typed columns for six types (vital, medication, allergy, problem/"medical condition", encounter, note) and one registry (`services/entry_types.py`) that drives forms, validation, signing and display.
- [x] Create, read, edit, delete (signed tombstone) and authenticated version history for every type; optimistic concurrency (409).
- [x] Integrity: versions bind record ID, entry type, patient, owner, author, version, previous MAC, timestamp, action, deletion state, provenance and validated fields; verified before disclosure and before modification; startup/`verify` reconciliation; read-time detection of wholesale entry deletion via authenticated patient association; withheld entries shown as an explicit "record incomplete" alert.
- [x] Academic form controls (A10): text (medication name etc.), number (vitals), checkbox (allergy active), radio (allergy severity), native date (all types except encounters), Flatpickr (encounter date), textarea (encounter documentation, clinical notes, condition notes). Server-side validation and CSRF on all.
- [x] Functional templates (patient sections, entry form/detail/delete/history, error states); FRONTEND_CONTRACT.md updated.
- [x] `python -m app.cli seed-demo --username U`: 5 fictional patients, 28 entries, 2 revisions, all through the signed write services; refuses re-run and unconfirmed accounts; never deletes.
- [x] Tests: **438 passed** (372 pre-existing + 66 new in `test_m3_clinical_entries.py`), application coverage **92%**.
- [x] Browser smoke test (gstack headless Chromium, Waitress, development config, throwaway installation): register → outbox confirm → login → seed via CLI while the server runs (picked up by re-verification) → patient page with six sections → encounter with Flatpickr (calendar opens, picks today) → markup in text shown escaped → allergy create with radio + checkbox, validation errors shown (400), edit → 2 versions, delete → 404 + 3-version history → raw DB tampering shows the withheld alert and hides the allergy. No console errors apart from the intentional 400/404 responses.

### Deviations / decisions for review
- **Schema bumped 3 → 4** (fail-closed on schema-3 installations; no migration).
- **Withheld entries are reported at patient level**, not per section: once columns may be forged the section is not trustworthy. Empty sections say "No verified …" while anything is withheld.
- **`IntegrityRuntime.entry_parents`** was added to the M2 runtime (built from authenticated audit events, updated after commit) to detect complete entry deletion at read time.
- **Seeder operator context:** writes outside an HTTP request are allowed only inside `records.operator_seed_context()` (CLI), for a verified and confirmed doctor. The audit actor is the doctor; provenance `curated-demo-v1` is in the signed payload.
- **Checkbox raw-value validation:** WTForms coerces any checkbox value to true; the raw value is validated instead (found by a test).
- **Deleted patients:** entries are not individually tombstoned; they become unreachable through the deleted patient.
- Not done (out of M3 scope or deferred): images (M4), Sentinel view (M4), `integrity_incidents` table (incidents are audit events), all-method `url_map` authorization sweep (planned P0 suite, M4), AI eligibility (M5), keyboard/screen-reader and dark-mode visual checks of the new pages.

**Deferral ladder if P0 slips** (apply in order; never cut security controls of shipped features):
1. Drop P2.
2. Drop P1 visualisations and completeness checks.
3. Reduce AI to a briefing only.
4. Drop the interactive timeline.
5. Collapse entry types to vitals, medications, allergies and notes.
6. Design pass reduced to tokens + shell.

## Milestone 2 — actual results (3 Dec 2026)

**M2 hardening:** session MACs cover idle fields; old sessions are rejected rather than re-signed. For this greenfield prototype the compatibility procedure is a separate fresh installation and new accounts, preserving the old files and audit history (README). Limiter capacity is 10,000 buckets, and all login attempts count. A failed post-commit checkpoint enters lockdown and returns an uncertain-outcome 503. See SECURITY.md for navigation and other limits.

Final hardening verification: **348 tests passed**, application coverage **92%**, `pip-audit` reported no known vulnerabilities, and `git diff --check` passed. Browser authentication smoke testing was not repeated in this pass; the previous M2 browser result below predates these changes.

### Done
- [x] Flask-SQLAlchemy + SQLite: foreign keys, WAL, `synchronous=FULL`, busy timeout, explicit `BEGIN`, single-writer lock (thread + OS file lock), single-server lock in `run.py`.
- [x] Explicit initialization (`python -m app.cli init-db`). It refuses existing databases or checkpoints; the app refuses to start without a database and never recreates it. Schema-version and key-fingerprint binding.
- [x] Schema: `installation_meta`, `audit_events` (append-only triggers), `users`, `user_sessions`, `auth_tokens` with unique and foreign-key constraints and CHECKs.
- [x] Authentication-state integrity: HMAC rows (session key, domain-separated), `state_version` and audited `(version, MAC digest)`, an in-memory expected state rebuilt from the verified chain (replay detection), reconciliation (deletion detection), fail-closed handling with `INTEGRITY_FAILURE` audit events, and the rule "never re-sign without verifying".
- [x] Shared audit chain and checkpoints (one per audit event), full startup verification, crash recovery (DB ahead, torn tail), integrity lockdown (503 writes + banner), `verify [--expect]` and `checkpoint-digest` CLI. Designed for reuse by clinical records.
- [x] Registration (field allowlist, email-validator, Argon2id, ≥15 characters, local blocklist, pattern and personal-info checks), duplicate handling, email confirmation (GET page → POST + CSRF, single use, 24 h, supersession, 3/h per account), resend.
- [x] Login (generic errors, constant Argon2 work, 5/min/IP and 20 attempts/h/account), server-side sessions (digest storage, HttpOnly + SameSite=Lax, Secure + `__Host-` with TLS, rotation, 30 min sliding idle, 8 h signed absolute, credential-version binding), logout (POST + CSRF).
- [x] Forgot and reset password (generic response, 30 min single-use tokens, all sessions revoked), password change (current password required, all sessions revoked, caller gets a new session), profile (full name and specialty only), active sessions page with per-session and "other sessions" sign-out, MAC-verified security activity.
- [x] Authenticated workspace shell (`/dashboard`) with the real doctor name, a working account menu and logout. Unimplemented modules are shown as unavailable with milestone tags; there is no preview banner and no sample data.
- [x] Safe redirects (`next` allowlisted to local GET routes, not auth pages); email links from `AURA_BASE_URL` only.
- [x] Tests: **330 passed** (209 pre-existing + 121 new), coverage 93%. `pip-audit`: no known vulnerabilities. `pip check`: OK.
- [x] Browser verification (headless Chromium against Waitress, development config):
  - register: a common password is rejected with both reasons; a valid passphrase succeeds
  - outbox email → confirmation page (database unchanged after GET) → POST confirms → link reuse is rejected
  - wrong password and unknown username produce the identical message
  - a protected page redirects to login, and login returns to it via `next`
  - cookie is HttpOnly + SameSite=Lax
  - dashboard shows the real name with no preview banner; account menu and sessions/activity page work; logout works
  - forgot → reset email → new password set → old password rejected → new password works → logout
  - all 192 requests went to 127.0.0.1, with no JS or CSP errors (only browser log lines for the intentional 400/401 page responses)
  - `verify` afterwards: OK, 21 events = 21 checkpoints

### Deviations / decisions for review
- **Flask-Limiter was not used.** A small in-memory limiter (`security/ratelimit.py`) is used instead: one fewer dependency, per-account keys and isolated tests. It shares Flask-Limiter's restart limitation.
- **`python -m app.cli verify` and `checkpoint-digest` were implemented now** (planned for M3), because the replay and rollback tests require them.
- **Flask `SECRET_KEY` is derived** from the session key (HMAC label `AURA-FLASK-SECRET-v1`) instead of reusing the raw key.
- **Registration enumeration hardening:** duplicate usernames and emails now receive the generic check-email redirect.
- **Tests were written after the core modules in this session**, not strictly before. The critical boundaries (atomic tokens, replay, truncation, rollback, crash recovery) all have dedicated tests now.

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
