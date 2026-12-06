# AGENTS.md — Authoritative development and security rules

This file is the **single authoritative source** of non-negotiable rules for every contributor, human or AI (Claude, Codex, Copilot, Cursor, etc.). Tool-specific files such as `CLAUDE.md` must reference this file and must not contradict it. If a specification in `docs/` conflicts with this file, stop and report the conflict.

## 0. Process rules

1. Implement only the currently approved milestone (see `docs/TASKS.md`). Do not add features, dependencies or infrastructure without explicit approval from the project lead.
2. Never silently change the approved stack: Python 3.12, Flask, SQLite, SQLAlchemy, Jinja2, Tabler (Bootstrap 5), vanilla JS, Chart.js, Flatpickr, Waitress, Argon2id, pytest, and OpenAI behind a provider-independent interface.
3. Forbidden without approval: Next.js, React, Tailwind, Clerk, Supabase, Sentry, CDNs, analytics or telemetry, background workers, additional databases.
4. Write security tests **before or together with** every security boundary (test-first or fixture-first).
5. Never skip, weaken, `xfail` or delete a failing test or a security check to obtain a green run.
6. Never claim untested functionality works. Never claim the application is unhackable.
7. After each milestone, run the tests, report the actual results, and update `docs/TASKS.md`.
8. Do not perform destructive operations (deleting data, keys, checkpoints, git history) without approval.

## 1. Secrets, keys and data

1. No secrets in the repository: no `.env`, API keys, key files, session tokens, databases, uploads, mail outbox contents or logs.
2. Four independent 32-byte keys (`session`, `record`, `audit`, `checkpoint`) live in `AURA_KEY_DIR`, outside the repository and outside SQLite.
3. Keys are created **only** by `python -m app.cli init-keys`, which refuses to run when keys, a database or a checkpoint file already exist. The application **must refuse to start** if any key is missing, malformed or duplicated. **Never generate replacement keys automatically.**
4. Never log or send to AI keys, passwords, session tokens, auth tokens or API keys. Never render or email keys, passwords, session tokens or API keys. Expiring, single-use confirmation and reset tokens may appear only in their intended emails, restricted outbox, dedicated URLs and corresponding POST forms; never in logs, audit records, debugging output, analytics, committed files or unrelated responses.
5. Synthetic patient data only. No real patient information anywhere.
6. External AI inference is disabled by default and may receive **only** verified curated synthetic demonstration data (see `docs/AI.md`). Paid API credentials must not be present during the security assessment.

## 2. Authorization and data access

1. Deny by default: every endpoint requires an authenticated session unless it is listed in `app/security/access_policy.py::PUBLIC_ENDPOINTS`.
2. All protected lookups go through `app/services/access.py`. Routes never query patient-scoped models directly.
3. Ownership is enforced **in SQL** (join to `patients.owner_id = current doctor`) and re-checked against the signed owner during integrity verification.
4. Foreign or nonexistent resources both return **404**. Denials are audited.
5. Every nested resource (entry, image, AI draft, search result, audit event) is resolved **through** its owned patient or doctor.
6. No admin web interface. Privileged operations are CLI-only (`python -m app.cli …`).

## 3. Input, output and requests

1. Server-side validation for every input. Client-side checks are UX only. Redirect targets must pass `app/security/redirects.safe_next`. Email links use `AURA_BASE_URL`, never the Host header.
2. Explicit field allowlists for every create and update operation. Services accept typed inputs, never `request.form`/`**kwargs`. `owner_id`, `patient_id`, `provenance`, `ai_assisted`, `is_deleted` and `version_no` are set server-side only.
3. SQLAlchemy ORM or bound parameters only. **Never** build SQL with string formatting or concatenation.
4. Jinja autoescaping stays on. **Never** use `|safe`, `Markup(...)` or `autoescape false` on user or AI content.
5. GET, HEAD and OPTIONS must never perform user-requested business-state mutations. Incidental authentication and integrity verification, security and access auditing, rate-limit bookkeeping, and bounded authenticated session renewal on qualifying GET requests are permitted. Never renew on static requests, background polling, HEAD or OPTIONS. CSRF protection covers POST, PUT, PATCH and DELETE globally, with no exemptions.
6. Uploads are untrusted: allowlisted types, size and pixel limits, re-encoded, random names, stored outside `static/`, served only through authorized routes.

## 4. Front-end rules

1. All front-end assets are vendored, version-pinned and served from `app/static/vendor/` with their licences. **No CDN, no external fonts, no external requests.**
2. The CSP is `default-src 'self'` with `script-src 'self'`, `style-src 'self'` and `object-src 'none'`, plus `base-uri 'none'`, `form-action 'self'` and `frame-ancestors 'none'`. **Never weaken the CSP** to accommodate a plugin. Replace or drop the plugin instead.
3. No inline `<script>` code, no inline event handlers (`onclick=`), no `style="…"` attributes. Data for JS is passed via `data-*` attributes or `<script type="application/json">` blocks.
4. Never present fabricated clinical statistics, security results or AI output as operational data. UI previews must be visibly labelled as previews, and controls that do not work must be disabled and labelled.

## 5. Integrity rules (authentication state since Milestone 2, clinical records from Milestone 3)

1. Every database write goes through `app/services/transactions.audited_write()` and records at least one audit event. The only exception is `maintenance_write()`, which is restricted to documented UNSIGNED columns. Never call `db.session.commit()` elsewhere.
2. Never re-sign a signed row without first verifying it (MAC + expected audited state). Re-signing an unverified row launders tampering.
3. Never create an installation implicitly: the database and checkpoint file are created only by `python -m app.cli init-db`.
4. All clinical writes go through `app/services/records.py` (version + current row + audit event in **one** transaction, then checkpoint).
5. All clinical reads go through integrity verification **before** disclosure. Records that cannot be authenticated or whose ownership cannot be established are **withheld** (quarantined), never shown with a warning.
6. Append-only: versions and audit events are never updated or deleted by the application. Delete = signed tombstone.
7. HMAC alone does not prevent replay, deletion or rollback. Freshness is established by reconciling against the authenticated audit chain and the checkpoints. Do not claim otherwise.
8. Never auto-repair integrity failures. Report, quarantine and lock down writes.

## 6. AI rules (implemented from Milestone 5)

1. The AI has no tools, no function calling, no database, filesystem, shell, credential or network access of its own.
2. AI output is untrusted: schema-validated, rendered escaped, never written to records without explicit physician approval.
3. Provider endpoints are fixed in code. Users can never choose an inference URL.
4. Timeouts, context and output limits, rate limits and concurrency-safe budget reservations are mandatory.
5. Application-enforced restrictions (deterministic, testable) must be described separately from model behaviour (probabilistic, not guaranteed).

## 7. Definition of done

A feature is done only when its requirements are implemented, its authorization boundaries are enforced, its functional **and** security tests pass, its error states are handled, its documentation reflects actual behaviour, and its limitations are disclosed.
