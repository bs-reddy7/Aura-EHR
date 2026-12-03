# AURA — Intelligent Electronic Health Record

University Health Informatics project: a locally hosted, security-first, AI-assisted EHR for physicians.

- **AURA Clinical:** records and physician workflows
- **AURA Intelligence:** AI-assisted retrieval and documentation
- **AURA Sentinel:** audit and integrity

> **Synthetic data only.** Never enter real patient information.
> **Status:** Milestone 2 is complete; Milestone 3 is in progress. See [docs/TASKS.md](docs/TASKS.md). Images and AI are **not yet implemented**.

**M3 (implementation complete, pending project-lead acceptance):** patient CRUD and six typed clinical entry types (vitals, medications, allergies, medical conditions, encounters, clinical notes) with signed versions, tombstones and verify-before-disclose. Images (M4) and AI (M5) are not implemented. Schema version **4** requires a new installation at unused paths; there is no migration. Do not initialize over or delete an existing M2/M3 installation; retain its database, checkpoints and keys separately.

## Requirements

Windows 10/11, Python 3.12. No Node.js is needed: front-end assets are vendored in `app/static/vendor/`.

## Setup (PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt   # runtime only: requirements.txt
Copy-Item .env.example .env          # then edit values; never commit .env
# Create the four keys ONCE (outside the repo; default %LOCALAPPDATA%\AURA\keys)
.\.venv\Scripts\python.exe -m app.cli init-keys
# Create the database and checkpoint file ONCE (default instanceura.db and %LOCALAPPDATA%\AURA\checkpoints)
.\.venv\Scripts\python.exe -m app.cli init-db
```

`init-keys` and `init-db` refuse to run over an existing installation. The app refuses to start without its keys or database and never recreates either. Back up the key directory, the database and the checkpoint directory **separately**.

### Legacy development sessions

The session MAC now covers idle activity. Sessions created by the older M2 code fail verification and are not accepted or re-signed. For this greenfield prototype, use a fresh development installation in **new, separate** key, database, checkpoint and outbox locations; preserve the old installation and its keys and audit history. This does not migrate accounts: register and confirm them again in the new installation. Never point `init-keys` or `init-db` at the old locations. For example, set `AURA_KEY_DIR`, `AURA_DB_PATH`, `AURA_CHECKPOINT_DIR` and `AURA_MAIL_OUTBOX_DIR` to distinct, unused paths outside the repository, then run the two initialization commands above. Keep the old paths and backups until the project lead explicitly authorizes any disposal.

### Demonstration data

1. Start the app, register a doctor (for example username `drdemo`) at `/register`, and confirm it with the link in the outbox (see below).
2. With the same `AURA_*` environment as the server, run:

```powershell
.\.venv\Scripts\python.exe -m app.cli seed-demo --username drdemo
```

This adds five fictional patients with 28 entries and two demonstration revisions (one dosage change, one tombstoned note). Writes go through the normal clinical services, so every row is validated, owner-bound, signed, audited and checkpointed, and labelled `curated-demo-v1` in its signed payload. It never deletes or overwrites data, refuses unconfirmed accounts, and refuses to run a second time for the same doctor. A running server picks up the change on its next request (external-change re-verification). The audit actor is recorded as the doctor; the seeding provenance is visible in the signed payload, not as a separate operator identity.

## Run

```powershell
.\.venv\Scripts\python.exe run.py            # http://127.0.0.1:5000  (Waitress)
```

`AURA_ENV` selects the configuration: `assessment` (the default and most restrictive), `development` (enables the `/dev/preview` UI preview), or `testing`.

### Registering and confirming an account (local outbox)

1. Open http://127.0.0.1:5000/register and create a doctor account (synthetic details only).
2. AURA writes the confirmation email as an `.eml` file to `instance\mail_outbox\` (or `AURA_MAIL_OUTBOX_DIR`). It is never served over HTTP. Open the newest file in a mail client or text editor and copy the `http://127.0.0.1:5000/confirm-email/...` link. If the line is wrapped with `=` characters (quoted-printable encoding), join it, or open the file in a mail client.
3. Open the link and press **Confirm my email**. The account is confirmed only by this POST, not by opening the link.
4. Sign in at `/login`. Password-reset emails arrive in the same folder.

For real email, set `AURA_MAIL_BACKEND=smtp` and the `AURA_SMTP_*` variables in `.env` (STARTTLS on 587 or TLS on 465). Links use `AURA_BASE_URL`, which must match the address you serve on.

### Integrity checks (operator)

```powershell
.\.venv\Scripts\python.exe -m app.cli verify                 # read-only; exit 1 on findings
.\.venv\Scripts\python.exe -m app.cli checkpoint-digest      # keep the printed digest OFF this machine
.\.venv\Scripts\python.exe -m app.cli verify --expect <digest>
```

If verification fails at startup, AURA runs in **integrity lockdown**: pages stay readable but every change, including sign-in, is refused until the operator investigates.

## Test

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m pip_audit -r requirements.txt
```

## Documentation

- [AGENTS.md](AGENTS.md): authoritative rules
- [docs/PRD.md](docs/PRD.md)
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- [docs/SECURITY.md](docs/SECURITY.md)
- [docs/DATABASE.md](docs/DATABASE.md)
- [docs/DESIGN.md](docs/DESIGN.md)
- [docs/AI.md](docs/AI.md)
- [docs/TESTING.md](docs/TESTING.md)
- [docs/TASKS.md](docs/TASKS.md)

## Notes for security assessors

Runs on loopback HTTP via Waitress. External AI is disabled and no API key is present. Documented limits (host-admin access, whole-set rollback without an external checkpoint digest, etc.) are listed in [docs/SECURITY.md](docs/SECURITY.md).

## Third-party assets

Tabler (MIT), Tabler Icons (MIT), Chart.js (MIT), Flatpickr (MIT), Inter (SIL OFL 1.1). Licences and hashes are in `app/static/vendor/`.
