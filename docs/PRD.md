# PRD — AURA Intelligent EHR

## Purpose

AURA is a locally hosted, security-first, AI-assisted Electronic Health Record (EHR) system designed from a physician's perspective. It is a university Health Informatics project (presentation **7 Dec 2026**, final submission **18 Dec 2026**) and will undergo authorized adversarial testing by other teams.

## Users

- **Doctor (only role).** Self-registers, confirms their email address, and manages **only their own** patients.
- **Operator (CLI only).** Initializes keys, runs integrity verification, and seeds the curated demo dataset. There is no web admin interface.

## Subsystems

| Subsystem | Responsibility |
|---|---|
| AURA Clinical | Authentication, patients, clinical entries, images, timeline, trends |
| AURA Intelligence | Patient briefings, patient-scoped Q&A, physician-approved documentation drafts |
| AURA Sentinel | Doctor-scoped audit history, integrity verification results, tamper detection |

## Mandatory academic requirements

| # | Requirement | Milestone |
|---|---|---|
| A1 | Public homepage and navigation | M1 ✅ |
| A2 | EHR information page and About Us page | M1 ✅ |
| A3 | Doctor registration | M2 ✅ |
| A4 | Username + password authentication | M2 ✅ |
| A5 | Strong-password guidance (≥ 15 characters, passphrases) | M2 ✅ (enforced server-side) |
| A6 | Email confirmation | M2 ✅ (local outbox; optional SMTP) |
| A7 | Email-based password recovery | M2 ✅ |
| A8 | Complete patient EHR CRUD | M3 |
| A9 | Strict doctor-specific patient isolation | M3 |
| A10 | ≥ 3 standard input fields, checkbox, radio, native date, JS date picker (Flatpickr), textarea | M3 |
| A11 | Secure image upload and display | M4 |
| A12 | System Usability Scale evaluation (conducted **externally**, no in-app questionnaire) | 6 Dec |

## Product requirements

- **P0:** application foundation; public pages; authentication; secure patient CRUD; required form types; secure images; basic patient workspace; record integrity; audit chain + protected checkpoints; basic Sentinel integrity view; security regression tests; SUS.
- **P1:** AI briefings; patient Q&A; documentation drafts; interactive timeline; health charts; completeness checks; enhanced security-event visualisation.
- **P2:** command palette; advanced version comparison; MFA; visual refinements.

## Out of scope / deferred

CSV export, admin web UI, agent frameworks, a local LLM implementation (interface only), TLS/LAN deployment (documented only), email change, account deletion, patient sharing between doctors, encryption at rest (rely on BitLocker), appointments/scheduling (UI preview placeholder only, see TASKS.md).

## Constraints

Runs locally on Windows (Waitress, loopback). No cloud deployment. No telemetry. Synthetic data only. External AI only for curated synthetic demo data.
