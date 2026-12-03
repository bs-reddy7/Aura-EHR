# Architecture

## Overview

```
Browser ──HTTP (127.0.0.1)──► Waitress (1 process, N threads) ──► Flask app (create_app)
  before_request: deny-by-default guard · session load (M2) · CSRF (Flask-WTF, global)
  blueprints: public · auth · dev_preview (development only) · clinical · intelligence · sentinel
  services:   access (ownership chokepoint) · records (single write path) · integrity · audit
              checkpoints · reconcile · uploads · mail
  after_request: security headers + CSP
Storage: SQLite (instance/aura.db) · AURA_KEY_DIR (4 keys) · AURA_CHECKPOINT_DIR · instance/uploads
         instance/mail_outbox
```

## Folder structure

```
run.py                     Waitress entry point (loopback by default)
app/
  __init__.py              create_app(): config → keys (fail-closed) → extensions → blueprints → hooks
  config.py                DevelopmentConfig · TestingConfig · AssessmentConfig (default)
  extensions.py            csrf (Flask-WTF); db/limiter added in their milestones
  cli.py                   python -m app.cli init-keys (more commands in later milestones)
  security/                keys.py · headers.py · access_policy.py · (sessions, tokens, passwords: M2)
  services/                (M2+) access.py · records.py · integrity.py · audit.py · checkpoints.py …
  models/                  (M2+) SQLAlchemy models
  public/ auth/ dev_preview/ clinical/ intelligence/ sentinel/   blueprints
  templates/               layouts/ (base, public, app) · components/ (Jinja macros) · per-blueprint pages
  static/                  css/aura.css · js/ (theme, shell, components, charts, csp-monitor) · vendor/
tests/                     conftest.py · test_*.py
docs/                      specifications (this folder)
```

## Configuration

`AURA_ENV` selects the configuration. The default is **assessment**, the most restrictive one.

| Setting | development | testing | assessment |
|---|---|---|---|
| DEBUG | on | off | off |
| Dev UI preview (`/dev/preview`) | registered | off unless a test enables it | **never registered** (startup error if forced) |
| Secure cookie flag | only if `AURA_TLS=1` | off | only if `AURA_TLS=1` |
| External AI | off unless explicitly enabled | off | **off** |

Configuration is read from environment variables (`.env` via python-dotenv, not loaded when testing). See `.env.example`.

## Startup sequence

1. Select config. Reject unknown `AURA_ENV`. Reject dev preview in assessment.
2. **Load the four keys from `AURA_KEY_DIR`.** If any key is missing, malformed or duplicated → raise `KeyConfigurationError` and refuse to start. Keys are never generated here.
3. (M3+) Verify the checkpoint chain → verify the audit chain → compare the head → reconcile → only then write the startup checkpoint. Any failure puts the app in **integrity lockdown** (writes refused).
4. Register blueprints, error handlers and security hooks.

## Request lifecycle

`before_request` deny-by-default guard → CSRF check on POST/PUT/PATCH/DELETE → view → `after_request` security headers.

## Concurrency model (M3+)

Waitress runs **one process**. Clinical mutations take a process-wide lock plus an OS file lock in the checkpoint directory, so CLI writers are serialized too. Inside the lock: `BEGIN IMMEDIATE` → version + current row + audit event → commit → checkpoint append + fsync. Running multiple processes is unsupported, and startup refuses if the lock is held.

## Deployment

Local only: `python run.py` binds to `127.0.0.1:5000`. Binding to a non-loopback address requires `AURA_ALLOW_NON_LOOPBACK=1` and is unsupported until TLS mode exists (deferred).
