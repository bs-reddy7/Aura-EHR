# Database

SQLite (`AURA_DB_PATH`, default `instance/aura.db`) via Flask-SQLAlchemy.

Every connection sets:
- `PRAGMA foreign_keys=ON`, `journal_mode=WAL`, `synchronous=FULL`, `busy_timeout=10000`, `trusted_schema=OFF`.
- The driver's implicit transactions are disabled; SQLAlchemy emits an explicit `BEGIN`.
- All writes are serialized by the writer lock.

**Initialization is explicit** (`python -m app.cli init-db`) and refuses to run if a database or checkpoints already exist. The app refuses to start if the database is missing and never recreates it. `installation_meta.schema_version` must match the code (currently **2**).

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

## Planned tables

| Table | Key columns | Milestone |
|---|---|---|
| `patients` | public_id, owner_id → users, allowlisted demographics, provenance (`user` / `curated-demo-v1`), is_deleted, current_version_no | M3 |
| `clinical_entries` | public_id, patient_id, entry_type (vital, medication, allergy, problem, encounter, note), typed columns, effective_date, provenance, is_deleted, current_version_no | M3 |
| `patient_images` | public_id, patient_id, stored_name, is_deleted, current_version_no (metadata lives in the signed manifest) | M4 |
| `record_versions` **append-only** | record_type, record_public_id, version_no (unique per record), payload (canonical JSON), mac, key_id, prev_mac, created_at | M3 |
| `integrity_incidents` | detected_at, scope, target, reason, detected_by (diagnostic only) | M3 |
| `ai_drafts`, `ai_budget` | see `docs/AI.md` | M5 |

## Relationships

- `users 1─* user_sessions`, `users 1─* auth_tokens`
- (M3) `users 1─* patients 1─* clinical_entries` / `patient_images` / `ai_drafts`
- `audit_events` reference public IDs (soft references), so the log survives tombstones

## Integrity rules

- **Delete** = a signed tombstone version (M3). The application never physically deletes clinical history or audit events.
- **State reconciliation:** every signed change appends an audit event with `(version_no, sha256(row_mac))`. The latest such event per object is the expected state.
- **Optimistic concurrency:** clinical updates carry `expected_version_no` (M3). Account updates re-check `state_version` inside the writer lock.
