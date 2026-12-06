# AURA — Intelligent Electronic Health Record

University Health Informatics project: a locally hosted, security-first, AI-assisted EHR for physicians.

- **AURA Clinical:** records and physician workflows
- **AURA Intelligence:** AI-assisted retrieval and documentation
- **AURA Sentinel:** audit and integrity

> **Synthetic data only.** Never enter real patient information.
> **Status (7 Dec 2026 presentation build):** milestones M1–M6 are implemented: clinical records, secure images, AURA Intelligence (offline FakeProvider by default) and AURA Sentinel. See [docs/TASKS.md](docs/TASKS.md) for what is verified and the known limitations. Live GroqCloud inference is implemented but **has not been verified against the live API**.

## Quick start for teammates (Windows, PowerShell)

Requires Python 3.12 and Git. No API key and no Node.js are needed.

```powershell
git clone https://github.com/bs-reddy7/Aura-EHR.git
cd Aura-EHR
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt

# Your OWN installation: four cryptographic keys (%LOCALAPPDATA%\AURA\keys) and a database
# (instance\aura.db, checkpoints in %LOCALAPPDATA%\AURA\checkpoints). Run each ONCE.
.\.venv\Scripts\python.exe -m app.cli init-keys
.\.venv\Scripts\python.exe -m app.cli init-db

# Start AURA in development mode with the local demo inbox (offline FakeProvider, no API key)
.\start-demo.ps1
```

If PowerShell refuses to run scripts, run once: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`, or start with `powershell -ExecutionPolicy Bypass -File .\start-demo.ps1`.

Then:

1. Open http://127.0.0.1:5000/register and register a **fictional** doctor. Use a new username and a new fictional email address (for example `dr.example@example.org`); an existing username or email never receives a confirmation link.
2. Open the newest `.txt` file in `instance\demo_inbox\port-5000_install-<id>\` (VS Code: Ctrl+click the link), or run `.\start-demo.ps1 -OpenLink` in a second terminal. Press **Confirm my email** on the page that opens, then sign in.
3. Seed the fictional demonstration patients (second terminal, repository root): `.\.venv\Scripts\python.exe -m app.cli seed-demo --username <your-username>`.
4. Stop the server with Ctrl+C.

Never commit `.env`, keys, databases, `instance\`, uploads or inbox/outbox files; they are git-ignored. Run the tests with `.\.venv\Scripts\python.exe -m pytest`.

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
# Create the database and checkpoint file ONCE (default instance\aura.db and %LOCALAPPDATA%\AURA\checkpoints)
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

By default `AI_PROVIDER=fake`: an offline, deterministic, template-based provider whose output is labelled "not AI". No data leaves the computer and no key is needed. Hosted inference (GroqCloud or OpenAI) is opt-in for a separate demonstration installation only, and only for unmodified records seeded from the pinned curated demonstration dataset; see `docs/AI.md` ("Enabling GroqCloud for the demonstration"). The assessment configuration refuses to start with any external AI key, a non-fake provider or external inference enabled. AURA is an educational prototype designed with GDPR principles in mind, not a certified GDPR-compliant product.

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

**Presentation start:** run `.\start-demo.ps1` from the repository root (add `-Groq` for GroqCloud, which prompts for the key with hidden input; add `-Installation separate` for the `%LOCALAPPDATA%\AURA-demo` installation on port 5077). The script uses an existing installation only. It starts AURA in development mode with the demo inbox enabled, fixed paths, port and base URL. It prints the application URL and the exact demo inbox folder, and restores the session's environment when the server stops. It refuses to start if the port is already in use. Without `AURA_ENV=development`, AURA runs in **assessment** mode (the default), where the demo inbox is deliberately disabled.

1. Open http://127.0.0.1:5000/register and create a doctor account (synthetic details only).
2. AURA writes the confirmation email as an `.eml` file to `instance\mail_outbox\` (or `AURA_MAIL_OUTBOX_DIR`). The link is on one unbroken line (outbox files use 8-bit encoding, not quoted-printable). In `AURA_ENV=development` only, AURA also writes a readable `.txt` copy to `instance\demo_inbox\port-<port>_install-<id>\` (or `AURA_DEMO_INBOX_DIR`): purpose, recipient, creation and expiry time, and the link on its own line, so Ctrl+click works in VS Code. Each installation has its own sub-folder. Alternatively, run `python -m app.cli open-link [--purpose confirmation|reset] [--no-browser]` in a terminal with the same `AURA_*` settings as the server; it opens the newest link of **that** installation in the default browser. Neither folder is ever served over HTTP. The demo inbox is disabled in assessment.
3. Open the link and press **Confirm my email**. The account is confirmed only by this POST, not by opening the link.
4. Sign in at `/login`. Password-reset emails arrive in the same folders.

On Windows, restrict the demo inbox to your own account once: `icacls instance\demo_inbox /inheritance:r /grant:r "%USERNAME%:(OI)(CI)F"` (from `cmd`; in PowerShell use `"${env:USERNAME}:(OI)(CI)F"`). `run.py` warns at startup if the port in `AURA_BASE_URL` differs from the port it serves on.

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

Tabler (MIT), Tabler Icons (MIT), Chart.js (MIT), Flatpickr (MIT), Inter (SIL OFL 1.1). Public site only: three.js 0.187.0 (MIT, bundled into `app/static/js/heart-stage.js`), the BodyParts3D heart model (© The Database Center for Life Science, CC BY 4.0, modified), GSAP 3.15.1 with ScrollTrigger (GreenSock Standard "No Charge" License, not OSI open source), Lenis 1.3.30 (MIT), Manrope and Instrument Serif (SIL OFL 1.1). The bundle and model are built from `frontend/heart/` (see its README); Node.js is only needed to rebuild them. Licences and hashes are in `app/static/vendor/`.
