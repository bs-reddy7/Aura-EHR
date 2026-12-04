# AURA — Intelligent Electronic Health Record

University Health Informatics project: a locally hosted, security-first, AI-assisted EHR for physicians.

- **AURA Clinical:** records and physician workflows
- **AURA Intelligence:** AI-assisted retrieval and documentation
- **AURA Sentinel:** audit and integrity

> **Synthetic data only.** Never enter real patient information.
> **Status:** Milestone 2 is complete; Milestone 3 is in progress. See [docs/TASKS.md](docs/TASKS.md). Images and AI are **not yet implemented**.

**Status (M6 implemented, pending project-lead review):** patient CRUD, six typed clinical entry types, secure medical images (JPEG/PNG, sanitized, privately stored, signed manifests) and the doctor-scoped AURA Sentinel page, all with signed versions, tombstones and verify-before-disclose. AURA Intelligence (M5) adds patient briefings, curated record Q&A, physician-reviewed documentation drafts and deterministic completeness checks through a privacy gateway; the default provider is an offline deterministic demonstration provider (not AI). M6 adds a verified clinical timeline, vital-sign trend charts and a verified physician dashboard. **Release plan:** AURA Intelligence is a presentation-only feature and will be removed entirely from the security-assessment release (deterministic completeness checks remain); see `docs/AI.md`. Schema version **6** requires a new installation at unused paths (including a new `AURA_UPLOAD_DIR`); there is no migration. Do not initialize over or delete an existing installation; retain its database, checkpoints, uploads and keys separately.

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

### Medical image storage

Images are stored under `AURA_UPLOAD_DIR` (default `instance\uploads`, git-ignored; it must not be inside `app\`). Back it up together with the database: a missing or altered file makes its image fail verification. AURA never deletes image files. Files left behind by a failed upload are not served and can be reviewed by the operator:

```powershell
.\.venv\Scripts\python.exe -m app.cli image-orphans               # list
.\.venv\Scripts\python.exe -m app.cli image-orphans --quarantine  # move to <AURA_UPLOAD_DIR>\orphaned (never deletes)
```

### AURA Intelligence

By default `AI_PROVIDER=fake`: an offline, deterministic, template-based provider whose output is labelled "not AI". No data leaves the computer and no key is needed. Real OpenAI inference is opt-in for local development only, and only for unmodified records seeded from the pinned curated demonstration dataset; see `docs/AI.md` ("Enabling real OpenAI inference locally"). The assessment configuration refuses to start with an API key, a non-fake provider or external inference enabled. AURA is an educational prototype designed with GDPR principles in mind, not a certified GDPR-compliant product.

### Demonstration data

1. Start the app, register a doctor (for example username `drdemo`) at `/register`, and confirm it with the link in the outbox (see below).
2. With the same `AURA_*` environment as the server, run:

```powershell
.\.venv\Scripts\python.exe -m app.cli seed-demo --username drdemo
```

This adds five fictional patients with 28 entries and two demonstration revisions (one dosage change, one tombstoned note). Writes go through the normal clinical services, so every row is validated, owner-bound, signed, audited and checkpointed, and labelled `curated-demo-v1` in its signed payload. It never deletes or overwrites data, refuses unconfirmed accounts, and refuses to run a second time for the same doctor. A running server picks up the change on its next request (external-change re-verification). The audit actor is the doctor, but every seeded event carries `channel: operator-cli` (browser actions carry `channel: web`), shown as an "Operator CLI" tag in AURA Sentinel; the provenance is also in the signed payload. Seeded patients have no images; upload fictional images through the browser.

Demo walkthrough (Intelligence): open a seeded patient → *AURA Intelligence* → *Generate briefing* → follow a source link → ask a curated question → *Generate draft* (encounter summary) → edit → tick the review box → *Approve as clinical note*. Demo walkthrough (images and Sentinel): sign in → Patients → a patient → *Upload image* (any JPEG/PNG) → open it, edit the caption, view history, delete → *AURA Sentinel* → *Verify my records now*. To demonstrate tamper detection on a **throwaway** installation only, flip a byte in a file under `<AURA_UPLOAD_DIR>\images\` and reload: the image is withheld, the patient page shows the integrity alert and Sentinel lists the record.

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
