# Database

SQLite (`AURA_DB_PATH`, default `instance/aura.db`) via Flask-SQLAlchemy.

Every connection sets:
- `PRAGMA foreign_keys=ON`, `journal_mode=WAL`, `synchronous=FULL`, `busy_timeout=10000`, `trusted_schema=OFF`.
- The driver's implicit transactions are disabled; SQLAlchemy emits an explicit `BEGIN`.
- All writes are serialized by the writer lock.

**Initialization is explicit** (`python -m app.cli init-db`) and refuses to run if a database or checkpoints already exist. The app refuses to start if the database is missing and never recreates it. `installation_meta.schema_version` must match the code (currently **6**); M2 and schema-3/4/5 installations require a separate fresh installation, with no automatic migration or overwrite.

Conventions:
- `id` is an internal integer primary key. `public_id` is a random UUIDv4 used in URLs and audit records.
- Timestamps are fixed-width ISO-8601 UTC strings (`2026-12-03T12:00:00.000000Z`), compared as text.

## Implemented tables (Milestone 2)

| Table | Columns (signed columns in **bold**) | Constraints |
|---|---|---|
| `installation_meta` | id=1, **install_id**, **schema_version**, **created_at**, **fpr_session/record/audit/checkpoint**, row_mac (audit key) | single row (`CHECK id=1`), immutable (triggers) |
| `audit_events` | seq (PK, explicit, contiguous), ts, actor_public_id, action, outcome, target_type, target_public_id, patient_public_id, owner_public_id, version_no, version_mac_digest, details (canonical JSON, ≤2 KB, no secrets/PHI), prev_mac, mac (unique), key_id; *all fields are covered by `mac`* | append-only (triggers), outcome CHECK, indexes on (target_type, target_public_id, seq) and (actor_public_id, seq) |
| `users` | id, **public_id**, **username** (unique), **email** (unique, lower-case), **full_name**, **specialty**, **password_hash** (Argon2id), **email_confirmed_at**, **credential_version**, **state_version**, **created_at**, row_mac | username length CHECK, version CHECKs |
| `user_sessions` | id, **public_id**, user_id → users (RESTRICT), **token_digest** (unique, SHA-256), **credential_version**, **created_at**, **last_seen_at**, **idle_expires_at**, **absolute_expires_at**, **revoked_at**, **revoke_reason**, **state_version**, row_mac; *unsigned:* user_agent | FK, index on user_id |
| `auth_tokens` | id, **public_id**, user_id → users (RESTRICT), **purpose** (`confirm_email`/`reset_password`), **token_digest** (unique), **credential_version**, **created_at**, **expires_at**, **consumed_at**, **superseded_at**, **state_version**, row_mac | purpose CHECK, index on (user_id, purpose) |

The signed payload for sessions and tokens includes the **owning user's public_id** (not the internal FK), so moving a row to another user breaks its MAC. See `docs/SECURITY.md` §3.3.

## Clinical tables (M3 schema 4; `patient_images` added in M4, schema 5)

| Table | Columns | Constraints |
|---|---|---|
| `patients` | id, public_id (unique UUID), owner_id → users (RESTRICT), full_name, date_of_birth, provenance, is_deleted, current_version_no | index on owner_id |
| `clinical_entries` | id, public_id (unique UUID), patient_id → patients (RESTRICT), entry_type, effective_date, provenance, is_deleted, current_version_no, plus typed nullable columns per type (below) | `entry_type` CHECK in the six types, `current_version_no >= 1`, index on patient_id |
| `patient_images` | id, public_id (unique UUID), patient_id → patients (RESTRICT), stored_name (unique, server-generated `<32 hex>.jpg/.png`), is_deleted, current_version_no | `current_version_no >= 1`, index on patient_id |
| `ai_drafts` (M5, schema 6) | id, public_id (unique UUID), patient_id → patients (RESTRICT), status (`pending`/`approved`/`rejected`), expires_at, current_version_no | status CHECK, version CHECK, index on patient_id; status and expiry must equal the latest signed draft version |
| `ai_budget` (M5) | day (PK, UTC `YYYY-MM-DD`), requests, reserved_micro_usd, spent_micro_usd | non-negative CHECK. **Unsigned operational counters**, written only by `services/ai/budget.py` through `maintenance_write` with conditional updates. Tampering can only raise or lower the *application* spending estimate (documented limit). |
| `record_versions` | id, record_type (`patient` / `clinical_entry` / `patient_image` / `ai_draft`), record_public_id, version_no, payload (canonical JSON), prev_mac, mac, key_id, created_at | unique (record_type, record_public_id, version_no); append-only triggers |

Typed columns of `clinical_entries` (`effective_date` is the date shown in the "Date" column):

| entry_type (UI label) | Date meaning | Columns |
|---|---|---|
| `vital` (Vital signs) | measured on | systolic_bp, diastolic_bp, heart_rate, oxygen_saturation (integers); temperature_c, weight_kg, height_cm (one-decimal strings; floats are never canonicalized) |
| `medication` | start date | medication_name, dosage, frequency, medication_status (active/paused/stopped/completed) |
| `allergy` | recorded on | substance, reaction, severity (mild/moderate/severe/life_threatening), allergy_active (bool) |
| `problem` (Medical conditions) | diagnosis date | condition_name, condition_status (active/chronic/in_remission/resolved), condition_notes |
| `encounter` | encounter date | encounter_reason, observations, documentation |
| `note` (Clinical notes) | note date | note_title, note_body |

The field registry `app/services/entry_types.py` is the single allowlist and validator. Columns of other types must be NULL; a populated foreign column fails verification. Validation: dates are ISO, not before 1900, not in the future and not before the patient's birth date; text is NFC-normalized without control characters and length-limited; numbers have explicit physiological ranges; vitals need at least one value and both or neither blood-pressure values, with systolic > diastolic.

The signed version payload (`AURA-CLINICAL-VERSION-v1`, record key) contains record_type, record_public_id, schema_version, owner_public_id, patient_public_id, author_public_id, version_no, prev_mac, created_at, action, key_id, `entry_type` (entries) and `data`. For entries `data` = {entry_type, patient_public_id, owner_public_id, effective_date, provenance, is_deleted, fields{…}}.

**Signed provenance (M5).** Patient and entry versions written by the seeding CLI carry `curated: {dataset: <pinned SHA-256>, item: "p<i>" / "p<i>.e<j>"}` in the signed payload (used for external-inference eligibility, `docs/AI.md`). Browser edits reset `provenance` to `user`. Notes created by approving an AI draft have `provenance='ai-assisted'` and `ai: {draft, provider, model, demo, sources[{record_type, public_id, version_no}]}` in their signed payload. **Draft versions** (`record_type='ai_draft'`) sign {patient, owner, status, title, body, kind, provider, model, demo, sources, unsupported, expires_at, approved_entry_public_id}.

**Image manifests.** As planned, image metadata lives only in the signed manifest (`record_versions.data`), not in `patient_images`: {patient_public_id, owner_public_id, stored_name, mime_type, byte_length, width, height, sha256 (of the stored re-encoded bytes), caption, provenance, is_deleted}. The row's stored_name and is_deleted must equal the latest manifest; the content fields (stored_name, MIME type, size, dimensions, SHA-256) must be identical in every version (image bytes are immutable; only the caption and the deletion state change). Files live under `AURA_UPLOAD_DIR` (see `docs/ARCHITECTURE.md`), never in the database.

## Planned tables

| Table | Key columns | Milestone |
|---|---|---|
| `integrity_incidents` | not implemented: incidents are authenticated `INTEGRITY_FAILURE` audit events, which Sentinel reads (doctor-scoped) | dropped in M4 (decision for review) |

## Relationships

- `users 1─* user_sessions`, `users 1─* auth_tokens`
- (M3) `users 1─* patients 1─* clinical_entries` / `patient_images` / `ai_drafts`
- `audit_events` reference public IDs (soft references), so the log survives tombstones

## Integrity rules

- **Delete** = a signed tombstone version. Deleting a patient hides all its entries (they are resolved only through a non-deleted patient); entry rows are not individually tombstoned. The application never physically deletes clinical history or audit events.
- **State reconciliation:** every signed change appends an audit event with `(version_no, sha256(row_mac))`. The latest such event per object is the expected state.
- **Optimistic concurrency:** clinical updates and deletes carry `expected_version_no`; a mismatch returns 409. Account updates re-check `state_version` inside the writer lock.
