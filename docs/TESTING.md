# Testing

## Running

```powershell
.\.venv\Scripts\python.exe -m pytest -q                 # all tests
.\.venv\Scripts\python.exe -m pytest -q --cov=app       # with coverage
.\.venv\Scripts\python.exe -m pip_audit -r requirements.txt   # dependency audit
```

Tests never read `.env`, never use real keys and never contact the network. Each test gets temporary keys (created through the same function as `init-keys`) and an **explicitly initialized** installation (`create_app(..., mode="init")`) with its own database, checkpoint directory and mail outbox. Attacks are simulated with direct `sqlite3`/file access (`raw_db` fixture). Time-dependent tests shift the application clock (`time_travel` fixture). Concurrency tests use real threads against a file database.

## Principles

- Security boundaries are written test-first or fixture-first.
- A failing security test is never skipped, weakened or deleted to get a green run.
- **Capability restriction ≠ model behaviour.** Tests prove application-enforced restrictions (no tools, scoped context, no auto-write, escaped output). They do **not** prove the model resists prompt injection. That is covered by a separate red-team checklist with qualitative results.

## Milestone 1 suite (implemented)

| File | Covers |
|---|---|
| `test_config_keys.py` | refuses to start with missing, malformed or duplicate keys; `init-keys` refuses over existing keys, DB or checkpoint; unknown `AURA_ENV` rejected; assessment is the default; dev preview cannot be enabled in assessment |
| `test_public_pages.py` | public pages and auth interfaces return 200, have navigation and a single `h1`; 404 page is generic |
| `test_security_headers.py` | exact CSP and the full header set on pages, errors and static files |
| `test_csrf_and_access.py` | POST/PUT/PATCH/DELETE without, with a forged or with another session's token → 400; valid token → accepted; non-allowlisted endpoints denied by default; `url_map` sweep in all three configs |
| `test_dev_preview.py` | preview available only in development; absent in assessment and testing |
| `test_static_hygiene.py` | no `\|safe`/`Markup`/inline scripts, handlers or `style=` in templates; no external URLs loaded; vendored file hashes match `MANIFEST.json` |
| `test_repo_hygiene.py` | `git check-ignore` covers `.env`, DBs, keys, uploads, outbox, checkpoints |

## Milestone 2 suite (implemented)

`test_m2_hardening.py` covers limiter capacity and atomic hits, normalized and high-cardinality login inputs, forwarded-header spoofing, checkpoint append/fsync and database commit failure, concurrent authentication during checkpoint failure, restart recovery, renewal versus revocation, navigation policy, legacy rejection and separate fresh-install compatibility.

| File | Covers |
|---|---|
| `test_m2_registration_confirmation.py` | successful registration (Argon2id hash, digest-only tokens, email in outbox, audit); invalid inputs; password policy; duplicate username and duplicate email generic responses; mass assignment; rate limits; confirmation and resend; concurrent token consumption |
| `test_m2_login_sessions.py` | server-side session with digest-only storage; cookie flags (and `__Host-`/Secure with TLS); generic invalid-login errors; identical responses + equal Argon2 work for unknown vs wrong password; case-insensitive username; per-IP and per-account (cross-IP) rate limits; **session fixation**; rotation revokes a presented old token; idle, sliding and absolute expiry; logout POST + CSRF only; logout revokes and the stolen cookie is dead; sign out other sessions; cannot revoke another doctor's session (404 + audited); protected GET/POST without a session; forged cookies and client-side flags ignored; **open-redirect** vectors; `next` round trip |
| `test_m2_password_account.py` | enumeration-resistant forgot-password; reset flow; GET does not consume; reuse, expiry, supersession; weak password does not burn the token; reset **revokes all sessions**; reset token invalid after a password change (credential binding); change requires current password, rotates the session and revokes others; profile field allowlist; email links ignore the Host header; outbox never served; tokens never logged; SMTP backend uses STARTTLS |
| `test_m2_integrity.py` | canonical vectors, tampering and replay detection including idle and last activity fields, append-only audit, startup verification and recovery, database rollback, and whole-set rollback limitation with external digest |

## Planned security suite (later milestones)

Implemented in M3/M4: authorization sweep, ownership tampering, mass assignment, record tampering, complete deletion, replay, image tampering and upload failure. Implemented in M5: **stale and double AI draft approval** · **AI provider failure** (timeout, 5xx, invalid JSON, oversize, bad citations, budget exhausted, concurrent budget reservation) · AI eligibility (spy provider) · output escaping.

## Milestone 3 suite (implemented)

| File | Covers |
|---|---|
| `test_m3_patient_boundary.py` | patient creation, ownership, CSRF, editing and stale version rejection, tombstones and history, patient/version tampering, deletion reconciliation, replay, ownership tampering, mass assignment, escaping, transaction rollback, checkpoint failure, Unicode normalization, concurrent stale edits and fresh read snapshots |
| `test_m3_clinical_entries.py` | create/read/edit/delete/history for all six types; signed payload bindings; typed vitals storage; 20 invalid-input cases plus service-level unknown-field/float/bool rejection; unknown type 404; mass assignment; escaping on all entry pages; academic form controls (text, number, checkbox, 4 radios, native date, Flatpickr, textarea); CSRF on create/edit/delete; authentication; cross-doctor and cross-patient nested access (GET + POST, audited); deleted-patient children; malformed IDs; stale edit/delete 409; field tampering, foreign-column injection, type tampering, movement between patients (same and other doctor), missing versions, complete deletion (live and after restart), replay of older signed state, tombstone resurrection, forged insert; commit, audit-append and checkpoint failures; no-session write refusal; concurrent stale edits; demo seeding (signed/audited, refusal to re-run, unconfirmed/unknown doctor, isolation, clean `verify`) |

## Milestone 4 suite (implemented)

| File | Covers |
|---|---|
| `test_m4_images.py` | upload/display/metadata/caption edit/409/delete/history; manifest bindings; EXIF and PNG text stripping, orientation; format from bytes not filename/MIME; GIF, BMP, WebP, SVG, EXE, HTML, malformed and truncated JPEG/PNG, oversized dimensions and pixel counts, decompression-bomb headers, animated PNG, empty upload, bad captions; 5 MB and 413 limits; traversal filenames; private storage (static route, config refusal inside `app/`, no paths disclosed); stored-name pattern; anonymous, cross-doctor, cross-patient, deleted-patient, deleted-image access; CSRF; mass assignment; modified bytes, swapped file, missing file, modified row/manifest, missing version, missing record, moved image (same/other doctor), replay, resurrection; staging, rename, audit, commit and checkpoint failures, orphan listing/quarantine, restart recovery; upload rate limit |
| `test_m4_sentinel.py` | authentication; accurate counts (active, deleted, child of deleted patient); empty account; doctor isolation of counts, problems and activity; withheld records listed by ID without content; missing records; parent-unverified children; lockdown display without global details; no false success; manual verification (CSRF, GET refused, audit outcome, no repair, rate limit); activity filters and pagination; tampered audit event shown as unverifiable; CLI seeder boundary (operator context ignored inside requests; query/header/cookie/form cannot select it; confirmed doctor; channel and provenance) |
| `test_m4_route_sweep.py` | every protected endpoint classified (owner-scoped vs self-scoped); anonymous GET → login, POST (valid CSRF) → 401 on all 38 route×method pairs; second doctor gets 404 on all 24 owner-scoped route×method pairs with no data change; self-scoped pages never contain the other doctor's identifiers |

## Milestone 5 suite (implemented)

| File | Covers |
|---|---|
| `test_m5_intelligence.py` | FakeProvider briefing vertical slice (sections, source links, demo label, citation disclaimer, no clinical writes, audit); curated Q&A, not-in-record, missing-fields; free text local only; tampered entries excluded and disclosed, missing records → incomplete, tampered patient → 404; app works without AI; external disabled by default; assessment refuses provider/key/external; invalid model and missing key → unavailable; fixed endpoint despite `OPENAI_BASE_URL`; pinned dataset; eligibility rules (unit); external payload minimization (no names, DOB, UUIDs, key, username, other patients; age only; aliases; no tools; strict schema; fixed model); user-created patient refused; identical-content user patient refused; user entry on curated patient excluded; edited curated entry and patient lose eligibility; provenance tampering; forged curated marker; HTTP cannot add marker; free text never external; cross-doctor/anonymous/CSRF; 10 malformed/oversized outputs; unsupported citations and HTML escaping; timeout and connection errors charged conservatively; circuit breaker; budget and request caps; 10-thread concurrent reservations; per-doctor rate limit; draft edit/confirm/CSRF/approval → signed ai-assisted note, `verify` clean; reject and expiry; stale sources → 409; concurrent approval → one note; draft status/expiry/version tampering; draft ownership tampering and cross-doctor; cross-patient drafts; external drafts structured only; drafts overview and Sentinel integration; deterministic completeness checks |
| `test_m4_route_sweep.py` (extended) | 9 new endpoints classified; anonymous denial on all 47 route×method pairs; second doctor 404 on all 32 owner-scoped pairs, including draft approve/edit/reject, with no data change |

## Milestone 6 suite (implemented)

| File | Covers |
|---|---|
| `test_m6_views.py` | timeline chronological order, clinical vs record dates, modification timestamps, type and date filters (including invalid and inverted ranges), pagination; owner scoping, anonymous redirect, deleted patients; tampered entries excluded with incomplete warning; tampered patient → 404; missing records → warning instead of empty result; escaping in timeline and dashboard; chart labels in chronological order, units, `null` for missing values, float temperature, empty charts without canvas, accessible table order; date range; 200-point bound with no zero fill (unit); CSP-compatible vitals page; dashboard real counts (deleted patient and entry excluded), activity and completeness; doctor isolation; integrity alert with exclusion; no import of Intelligence by dashboard and view modules (subprocess) |
| `test_m4_route_sweep.py` (extended) | 49 anonymous and 34 cross-doctor route×method pairs |

## Local demo inbox suite (6 Dec 2026)

| File | Covers |
|---|---|
| `test_demo_inbox.py` | **Root-cause regression:** outbox `.eml` is 8-bit and contains the full link on one line. Inbox `.txt`: purpose, recipient, created and expires fields, link on its own line, and the configured base URL and port (5077). `AURA_PORT` drives the default base URL. Unique file per email. Installations sharing an inbox root get separate folders and never see each other's links, or links for another port. The link confirms only through the CSRF-protected POST and only once. GET changes nothing. Invalid and expired (25 h) confirmation links are rejected. The reset flow works; reused and expired (31 min) reset links are rejected. An unknown address writes nothing and gets the same page. The inbox is off in testing, refused by assessment, and not used with SMTP. It is not reachable over HTTP and no route mentions it. Tokens are not logged. A failed inbox write does not break delivery. `open-link` opens the newest link without printing the token, filters by purpose, and refuses outside development. |

Every test installation gets its own temporary `AURA_DEMO_INBOX_DIR` (conftest), so tests never write to `instance/demo_inbox`.

## GroqCloud provider suite (6 Dec 2026)

| File | Covers |
|---|---|
| `test_ai_groq.py` | off by default, explicit enablement, settings from the server environment, unknown providers rejected; fixed Groq endpoint with the real SDK client despite `OPENAI_BASE_URL` and config overrides, no retries, no organization/project; ambient `OPENAI_ORG_ID` / `OPENAI_PROJECT_ID` / `OPENAI_CUSTOM_HEADERS` / `OPENAI_ADMIN_KEY` block the provider; redirected client fails closed; model allowlist (8 rejected identifiers, exact two-model set); browser cannot choose model, provider, endpoint or tools; exact request shape per model (strict `json_schema`, fixed reasoning options, no tools/tool_choice/functions/stream); schemas meet strict-mode rules; limits and citations re-validated after strict output; `<think>`, fenced, extra-key and empty content discarded; `length`, `content_filter`, refusal, null content and empty choices fail safely; 429 → `provider_rate_limited`, not retried, charged conservatively, audited; 500/503/498/400/401/404, timeout and connection errors fail safely with no record change; rate limits open the circuit breaker; budget cap blocks before any request; minimized payload for briefing, Q&A and draft; user-created patients, user-authored notes, free text, edited curated records, tampered entries/patients and forged curated markers never sent; cross-doctor, anonymous and CSRF-less requests never reach the provider; draft requires physician approval and records provider/model; UI names the hosted provider and model, not local, not clinically validated; FakeProvider still labelled "not AI"; unavailable Groq leaves the EHR working; each provider receives only its own key; the key never appears in pages, audit events, Sentinel or logs, even when an SDK error echoes it; assessment refuses the Groq provider and keys (including from the environment); default app imports no adapter or SDK (subprocess); FakeProvider works with sockets blocked |

No test makes a network call or uses a real API key. The OpenAI SDK client class is replaced by a recording fake (for both the OpenAI and the Groq adapter), so the exact request that would be sent can be asserted. Model behaviour under prompt injection is **not** covered by automated tests (see `docs/AI.md`).

Not covered by automated tests: visual layout, keyboard-only navigation, screen readers, real disk-full behaviour (simulated with monkeypatching), and concurrent uploads racing the operator orphan command.

## Interface suites (UI passes, December 2026)

| File | Covers |
|---|---|
| `test_public_site.py` | public site shell on all public pages; marketing honesty labels; genuine demo HMACs; heart model attribution and size budgets; bundle hygiene; Intelligence copy removed without the blueprint |
| `test_clinical_ui.py` | no navigation placeholders; active navigation and breadcrumbs; directory details and per-patient view/edit/delete actions; empty states; patient form labels, required markers and linked errors; Add/Edit/Delete reachable for every record section; accessible radio cards, switch, unit suffixes and Flatpickr hook; delete confirmations; patient history; Intelligence links absent without the blueprint |

## Assignment requirements traceability

`docs/REQUIREMENTS.md` maps every mandatory requirement of the assignment (ISHProject2627) to its page, route, form, verification procedure and actual result (PASS / FAIL / NOT TESTED), separately from optional enhancements. It records the end-to-end browser workflow run on 4 December 2026.

## Manual / browser verification (each milestone)

Start the app, visit every page in light and dark mode at mobile and desktop widths, and confirm there are no console errors, no CSP violations (CSP spike page shows 0) and no external requests (network panel).
