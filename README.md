# AURA — Intelligent Electronic Health Record

University Health Informatics project: a locally hosted, security-first, AI-assisted EHR for physicians.

- **AURA Clinical:** records and physician workflows
- **AURA Intelligence:** AI-assisted retrieval and documentation
- **AURA Sentinel:** audit and integrity

> **Synthetic data only.** Never enter real patient information.
> **Status:** Milestone 1 (foundation and UI shell). See [docs/TASKS.md](docs/TASKS.md). Authentication, records, integrity and AI are **not yet implemented**.

## Requirements

Windows 10/11, Python 3.12. No Node.js is needed: front-end assets are vendored in `app/static/vendor/`.

## Setup (PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt   # runtime only: requirements.txt
Copy-Item .env.example .env          # then edit values; never commit .env
# Create the four keys ONCE (outside the repo; default %LOCALAPPDATA%\AURA\keys)
.\.venv\Scripts\python.exe -m app.cli init-keys
```

`init-keys` refuses to run if keys, a database or checkpoints already exist. The app refuses to start without its keys and never generates replacements. Back up the key directory separately from the database.

## Run

```powershell
.\.venv\Scripts\python.exe run.py            # http://127.0.0.1:5000  (Waitress)
```

`AURA_ENV` selects the configuration: `assessment` (the default and most restrictive), `development` (enables the `/dev/preview` UI preview), or `testing`.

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
