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

Cross-doctor authorization sweep over `url_map` (all methods) · ownership tampering · clinical mass assignment · record tampering · **complete record deletion** · **replay of old record versions** · **image tampering** and upload failure · **stale and double AI draft approval** · **AI provider failure** (timeout, 5xx, invalid JSON, oversize, bad citations, budget exhausted, concurrent budget reservation) · AI eligibility (spy provider) · output escaping.

## Milestone 3 suite (implemented)

| File | Covers |
|---|---|
| `test_m3_patient_boundary.py` | patient creation, ownership, CSRF, editing and stale version rejection, tombstones and history, patient/version tampering, deletion reconciliation, replay, ownership tampering, mass assignment, escaping, transaction rollback, checkpoint failure, Unicode normalization, concurrent stale edits and fresh read snapshots |
| `test_m3_clinical_entries.py` | create/read/edit/delete/history for all six types; signed payload bindings; typed vitals storage; 20 invalid-input cases plus service-level unknown-field/float/bool rejection; unknown type 404; mass assignment; escaping on all entry pages; academic form controls (text, number, checkbox, 4 radios, native date, Flatpickr, textarea); CSRF on create/edit/delete; authentication; cross-doctor and cross-patient nested access (GET + POST, audited); deleted-patient children; malformed IDs; stale edit/delete 409; field tampering, foreign-column injection, type tampering, movement between patients (same and other doctor), missing versions, complete deletion (live and after restart), replay of older signed state, tombstone resurrection, forged insert; commit, audit-append and checkpoint failures; no-session write refusal; concurrent stale edits; demo seeding (signed/audited, refusal to re-run, unconfirmed/unknown doctor, isolation, clean `verify`) |

Not covered by automated tests: visual layout, keyboard-only navigation, screen readers. The cross-doctor `url_map` sweep with all methods (planned) is still limited to the existing GET sweep plus the explicit route tests above.

## Manual / browser verification (each milestone)

Start the app, visit every page in light and dark mode at mobile and desktop widths, and confirm there are no console errors, no CSP violations (CSP spike page shows 0) and no external requests (network panel).
