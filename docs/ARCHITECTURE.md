# Architecture

## Overview

```
Browser ──HTTP (127.0.0.1)──► Waitress (1 process, 8 threads) ──► Flask app (create_app)
  before_request: CSRF (Flask-WTF, global) · integrity freshness check · server-side session load
                  · deny-by-default guard
  blueprints: public · auth · account · clinical (dashboard, patients, clinical entries, images) · sentinel · intelligence
              · dev_preview (development only)
  services:   transactions (single audited write path) · audit · checkpoints · verification
              · auth_state · accounts · mail · integrity (canonical + HMAC) · access (owner-scoped reads)
              · records (signed clinical writes + verification) · entry_types (typed registry) · demo_seed
              · images (sanitize + private storage) · sentinel (doctor-scoped activity)
              · ai/ (gateway, providers, openai_compat, openai_provider, groq_provider, eligibility, schemas, budget, drafts)
              · quality (deterministic completeness) · clinical_views (timeline, trends) · dashboard
  after_request: session cookie · security headers + CSP
Storage: SQLite (AURA_DB_PATH) · AURA_KEY_DIR (4 keys) · AURA_CHECKPOINT_DIR (checkpoints, locks,
         recovery/) · instance/mail_outbox (private) · AURA_UPLOAD_DIR (staging/, images/, orphaned/; private)
```

## Folder structure

```
run.py                     Waitress entry point (loopback; single-server lock)
app/
  __init__.py              create_app(env, overrides, mode=serve|init|verify)
  config.py                DevelopmentConfig · TestingConfig · AssessmentConfig (default)
  extensions.py            csrf
  cli.py                   python -m app.cli init-keys | init-db | verify [--expect] | checkpoint-digest | seed-demo
  errors.py                generic error pages (400/401/404/405/413/429/500/503)
  models/                  audit.py (installation_meta, audit_events) · auth.py (users, user_sessions, auth_tokens)
  security/                keys · headers · access_policy · sessions · passwords · tokens · ratelimit · redirects
                           data/common_passwords_15plus.txt (+ SOURCE.md)
  services/                clock · integrity · database · writer · checkpoints · audit · auth_state
                           verification · transactions · installation · accounts · mail
  public/ auth/ account/ clinical/ dev_preview/ intelligence/ sentinel/   blueprints
  templates/               layouts/ (base, public, app, workspace) · components/ui.html · per-blueprint pages
  static/                  css/aura.css (app) · css/site.css + js/site.js + js/heart-stage.js (public site; built from frontend/heart/) · img/product/ (screenshots of fictional data) · js/ · vendor/ (pinned, SHA-256 manifest)
  static_versioning.py     url_for('static') appends ?v=<SHA-256 prefix> (cache busting; HTML is no-store, static files cached 1 h); web fonts excluded
tests/                     conftest.py (fixtures + helpers) · test_*.py
docs/                      specifications
```

## Configuration

`AURA_ENV` selects the configuration. The default is **assessment**, the most restrictive one.

| Setting | development | testing | assessment |
|---|---|---|---|
| DEBUG (Werkzeug debugger) | off | off | off |
| Dev UI preview (`/dev/preview`) | registered | off | **never registered** (startup error if forced) |
| Secure cookie / `__Host-` prefix / HSTS | only if `AURA_TLS=1` | off | only if `AURA_TLS=1` |
| Argon2id cost | t=3, m=64 MiB, p=4 | t=1, m=1 MiB, p=1 (speed) | t=3, m=64 MiB, p=4 |
| External AI | off unless explicitly enabled | off | **off** |

Configuration comes from environment variables (`.env` is loaded by `run.py` and the CLI, never by tests). Tests must supply every path explicitly. See `.env.example`.

## Startup sequence (`create_app`)

1. Select config. Reject an unknown `AURA_ENV` and unsafe combinations (dev preview, debug or external AI in assessment; CSRF disabled; missing paths; invalid mail backend or base URL).
2. **Load the four keys.** Missing, malformed or duplicate keys → `KeyConfigurationError`. Keys are never generated.
3. `mode="init"`: refuse if a database or checkpoints exist, then create the checkpoint header → schema + triggers → `installation_meta` → genesis audit event → first checkpoint. Otherwise: refuse to start if the database file is missing (never recreated).
4. Check that `installation_meta` key fingerprints match the loaded keys (mismatch → refuse) and that the schema version matches.
5. Full verification (`services/verification.py`): meta MAC → checkpoint file → audit chain → checkpoints vs chain (crash recovery in `serve` mode) → expected auth state → reconciliation. Fatal findings → **integrity lockdown**; object findings → quarantine at use.
6. `serve` mode, not in lockdown: write `CHECKPOINT_RECOVERED` (if any) and `APP_STARTED` audit events.
7. Register blueprints, hooks, error handlers.

## Request lifecycle

1. CSRF check on POST/PUT/PATCH/DELETE.
2. `refresh_if_changed`: if the DB audit head or checkpoint file changed outside this process, re-verify under the writer lock.
3. `load_request_session`: cookie → digest → session + user rows → MAC + expected-state checks → revocation/expiry/credential-version checks → `g.user`. Allowlisted document GET requests with browser navigation fetch mode renew the signed idle expiry at most once per minute through an audited write; static, polling and HEAD/OPTIONS requests do not renew it. The fetch header is not an authentication signal and can be forged.
4. Deny-by-default guard.
5. View.
6. `after_request`: set or clear the session cookie, then security headers.

## Write path and concurrency

- Waitress runs **one process**; `run.py` holds `<checkpoint_dir>/.server.lock` and refuses a second server.
- Every write uses `audited_write()`:
  1. Process-wide re-entrant lock plus an OS file lock (`.writer.lock`, so CLI writers are serialized too).
  2. Roll back to a fresh snapshot.
  3. Consistency check.
  4. Mutations + audit events.
  5. Commit.
  6. One checkpoint line per event (fsync).
  7. Update the in-memory expected state.
- Expensive Argon2 work happens **outside** the lock; inside, `state_version` is re-checked to reject concurrent changes.

## Clinical entries (M3)

Generic typed design: one `clinical_entries` table, one field registry (`services/entry_types.py`) and one set of routes/services/templates for all six types.

```
route (clinical/__init__.py)        form class generated per type from the registry (CSRF + binding only)
  → access.owned_patient / owned_entry / patient_record   (reads: owner-scoped SQL → verify → plain copies)
  → records.create_entry / change_entry                   (writes: audited_write → verify → validate → sign → audit)
      → entry_types.validate_entry                         (authoritative server-side validation)
```

Reads hold the writer lock while verifying so the in-memory expected state and the SQLite snapshot agree. Values passed to templates are copies because reporting an integrity failure rolls back the session. `IntegrityRuntime.entry_parents` (entry → patient, from authenticated audit events) supports detection of entries deleted wholesale.

## Medical images (M4)

```
POST /patients/<id>/images/new
  route: CSRF → owned patient (404) → per-doctor upload rate limit → read ≤ 5 MB + 1 byte
  records.create_image:
    1. validate caption; images.sanitize(bytes)                    (outside the writer lock)
    2. images.stage(): staging/<random>.part, exclusive create, fsync
    3. audited_write(): session + owner check → owned_patient → patient_images row
       → signed manifest version → IMAGE_CREATED audit event → os.replace(staging → images/<random>.<ext>)
    4. commit → checkpoint (fsync) → in-memory expected state
```

| Failure point | Database | File | Result |
|---|---|---|---|
| Sanitization, staging write | nothing | nothing (staged file removed) | 400 / 500 |
| Inside the transaction before the rename (patient, audit, flush) | rolled back | staged file removed | 404 / 500 |
| Rename into `images/` | rolled back | staged file removed | 500 |
| Commit after the rename | rolled back | **orphan** in `images/`: unreferenced, never served, logged, never deleted automatically | 500; operator runs `image-orphans` |
| Checkpoint after commit | committed | referenced, kept | 503 "do not retry" + lockdown; restart recovery appends the checkpoint |

SQLite and the filesystem are **not** committed atomically together; the ordering only guarantees that a committed record never points at a file that was not fully written, and that no file referenced by a committed record or any retained version is removed. Reads: `images.read_verified()` opens `images/<stored_name>` (name checked against `^[0-9a-f]{32}\.(jpg|png)$`), reads at most `byte_length + 1` bytes once, compares length and SHA-256 with the verified manifest and returns those bytes, which are what the route sends. The file route sets the manifest MIME type, `nosniff`, `Cache-Control: no-store, private` and `Content-Disposition: inline; filename="image.<ext>"` (never the client filename).

## AURA Sentinel (M4)

`/sentinel/` runs `access.verify_doctor_records()` live: the doctor's patients (owner-scoped SQL, including tombstoned), their entries and images (including file bytes), plus records that the authenticated audit state (`rt.record_links`) assigns to this doctor but that no longer exist. Results are counts and (type, public ID, reason) problem rows, never clinical content. `POST /sentinel/verify` (CSRF, 5 per 5 minutes per doctor) runs the same check and appends a `RECORDS_VERIFIED` audit event. Activity (`/sentinel/activity`) is filtered by `services/sentinel.py` (own actions plus actor-less system events about the doctor's account or authenticated records), MAC-verified per row, paginated (25) and filterable by category and outcome. Installation-level information is limited to the lockdown flag and the last verification timestamp; checkpoint and global audit inspection stay CLI-only.

## Longitudinal views and dashboard (M6)

```
route ─► access.patient_overview(owner, patient)    verified snapshot (writer-lock read, owner-scoped SQL,
          │                                         patient/entry/image chains, signed timestamps, withheld)
          ├─► clinical_views.timeline(...)          pure: filter, order, paginate
          └─► clinical_views.vital_trends(...)      pure: chronological series, null gaps, bound 200
/dashboard ─► dashboard.build(owner) ─► access.verify_doctor_records (counts, integrity)
                                     └► access.patient_overview × ≤50 newest patients ─► quality.completeness_checks
```

The view modules never query the database, so only verified data reaches them. None of these modules imports Intelligence.

## AURA Intelligence (M5; presentation release only)

See `docs/AI.md` for the full design. Request flow: `app/intelligence` route (CSRF on every POST) → `services/ai/gateway.run()` → `prepare()` (writer-lock snapshot, owner-scoped SQL, `verify_patient` / `verify_entry`, missing-record detection via `rt.record_links`, eligibility per record for external providers) → `build_payload()` → budget reservation (external) → `provider.generate()` → `schemas.validate()` + alias check → `AI_REQUEST` audit event → escaped rendering. Drafts: `services/ai/drafts.py` (signed `ai_draft` versions; approval calls `records.insert_entry_in_tx`, the same function `create_entry` uses, inside one audited transaction). Startup / `verify` reconciliation and Sentinel also verify drafts. The provider object is built per request from server configuration; the OpenAI and Groq clients (same SDK, shared `openai_compat.py`) are constructed with fixed `base_url`s.

## Deployment

Local only: `python run.py` binds to `127.0.0.1:5000`. Binding to a non-loopback address requires `AURA_ALLOW_NON_LOOPBACK=1` and is unsupported until a TLS mode exists (deferred).
