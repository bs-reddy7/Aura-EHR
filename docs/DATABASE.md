# Database

SQLite (`instance/aura.db`) via SQLAlchemy with WAL mode and `PRAGMA foreign_keys=ON`. Tables are introduced in the milestone shown. **No tables exist in Milestone 1.**

Conventions:
- `id` is an internal integer primary key. `public_id` is a random UUIDv4 used in URLs.
- All timestamps are UTC.
- Append-only tables are protected by `BEFORE UPDATE` / `BEFORE DELETE` triggers that `RAISE(ABORT)`.

## Tables

| Table | Key columns | Milestone |
|---|---|---|
| `meta` | install_id, schema_version, key fingerprints | M2 |
| `users` | public_id, username (unique), email (unique), password_hash, full_name, specialty, email_confirmed_at, credential_version, auth_mac | M2 |
| `user_sessions` | user_id, token_digest (unique), created_at, absolute_expires_at, last_seen_at, idle_expires_at, revoked_at, revoke_reason, row_mac | M2 |
| `auth_tokens` | user_id, purpose (confirm/reset), token_digest (unique), expires_at, consumed_at, superseded_at, row_mac | M2 |
| `patients` | public_id, owner_id → users, allowlisted demographics, provenance (`user` / `curated-demo-v1`), is_deleted, current_version_no | M3 |
| `clinical_entries` | public_id, patient_id, entry_type (vital, medication, allergy, problem, encounter, note), typed columns, effective_date, provenance, is_deleted, current_version_no | M3 |
| `patient_images` | public_id, patient_id, stored_name, is_deleted, current_version_no (metadata lives in the signed manifest) | M4 |
| `record_versions` **append-only** | record_type, record_public_id, version_no (unique per record), payload (canonical JSON), mac, key_id, prev_mac, created_at | M3 |
| `audit_events` **append-only** | seq, ts, actor_public_id, action, outcome, target_type, target_public_id, patient_public_id, owner_public_id, version_no, version_mac_digest, details (no PHI), prev_mac, mac, key_id | M3 |
| `integrity_incidents` | detected_at, scope, target, reason, detected_by (diagnostic only, never authoritative) | M3 |
| `ai_drafts` | public_id, patient_id, requested_by, kind, provider, model, source_versions, output, status, expires_at, approved_version_id | M5 |
| `ai_budget` | day, reserved_micro_usd, spent_micro_usd, cap_micro_usd, request counts | M5 |

## Relationships

- `users 1─* patients 1─* clinical_entries` / `patient_images` / `ai_drafts`
- `users 1─* user_sessions`, `auth_tokens`
- Every versioned row `1─* record_versions` (by record_type + record_public_id)
- `audit_events` reference public IDs (soft references), so the log survives tombstones

## Integrity rules

- **Delete** = a signed tombstone version (`action=delete`, `is_deleted=1`). There is no physical deletion of clinical history.
- **Optimistic concurrency:** updates carry `expected_version_no`. A mismatch → 409.
- **Canonical payloads and signed fields:** see `docs/SECURITY.md` §3. Golden test vectors freeze the format.
- **Verification of a record:**
  1. latest MAC is valid
  2. version chain is contiguous with valid `prev_mac` links
  3. canonical(current row) equals the latest payload
  4. signed owner/patient match the access path
  5. reconciliation against the audit expected state (freshness)
