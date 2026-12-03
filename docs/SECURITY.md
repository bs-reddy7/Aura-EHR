# Security — threat model, controls and limits

Status legend: **[M1]** implemented in Milestone 1 · **[Mn]** planned for milestone n.

## 1. Adversary and boundary

- **Primary adversary:** an *authenticated* doctor (self-registration is open). They use scanners and AI assistants, may have the source code, and access the app over HTTP on the machine where it runs.
- **Secondary adversary (tamper detection):** someone who can read and modify the SQLite file, the upload store and the checkpoint file, **but cannot read the key directory**.
- **Out of scope:** an unrestricted host administrator, or anyone who can read `AURA_KEY_DIR`. Such a person can forge every MAC, roll back every file and impersonate any user. **AURA does not and cannot protect against this.**
- **Not encrypted at rest:** the database is not encrypted at rest. Rely on Windows BitLocker.

## 2. Controls

| Threat | Control | Status |
|---|---|---|
| Unauthenticated access | Deny-by-default `before_request` guard with an explicit `PUBLIC_ENDPOINTS` allowlist | [M1] guard; [M2] sessions |
| Cross-doctor access (IDOR) | `services/access.py` chokepoint, owner filter in SQL, signed owner re-check, 404 for foreign or missing resources, UUID public IDs | [M3] |
| XSS | Jinja autoescape; `\|safe`/`Markup` banned (test-enforced); strict CSP with no inline script or style | [M1] |
| CSRF | Flask-WTF on POST/PUT/PATCH/DELETE globally, no exemptions; GET never mutates | [M1] |
| Clickjacking | `frame-ancestors 'none'`, `X-Frame-Options: DENY` | [M1] |
| SQL injection | ORM / bound parameters only | [M3] |
| Credential attacks | Argon2id; passwords of 15–256 characters with passphrases and paste allowed; local common-password list; rate limiting; enumeration-safe responses | [M2] |
| Session theft or fixation | Server-side sessions: 32-byte random token in an HttpOnly, SameSite=Lax cookie; DB stores only the SHA-256 digest; idle (30 min) and absolute (8 h) expiry enforced server-side; rotated on login; all sessions revoked on password reset or change | [M2] |
| Token reuse or races | Single-use tokens consumed by a conditional `UPDATE … WHERE consumed_at IS NULL` affecting exactly 1 row, in the same transaction as the effect | [M2] |
| Mass assignment | Explicit field allowlists and typed service inputs | [M3] |
| Malicious uploads | JPEG/PNG allowlist, 5 MB and pixel limits, Pillow verify + re-encode, random names, private store, nosniff | [M4] |
| Information disclosure | Debug off outside development; generic error pages; `no-store` caching; Server header `AURA` | [M1] |
| Supply chain | Pinned Python deps (`pip-audit`); vendored front-end assets with recorded SHA-256 (`app/static/vendor/MANIFEST.json`, test-verified) | [M1] |
| Prompt injection / data leakage via AI | See `docs/AI.md` | [M5] |

Security headers on every response **[M1]**:
- `Content-Security-Policy: default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'`
- `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Cross-Origin-Opener-Policy: same-origin`, `Cross-Origin-Resource-Policy: same-origin`
- `Permissions-Policy` disabling camera, microphone, geolocation, payment and USB
- `Cache-Control: no-store` on HTML responses

(`img-src data:` is needed only because the vendored Tabler/Bootstrap CSS draws form controls such as checkbox ticks and select arrows with `data:` SVG images. Scripts and styles remain `'self'` only.)

## 3. Record integrity design [M3–M4]

- **Keys:** `session`, `record`, `audit` and `checkpoint` (32 random bytes each) live in `AURA_KEY_DIR`. They are created only by `python -m app.cli init-keys`. A missing key means the app refuses to start; keys are never auto-generated. Key fingerprints are stored in `meta` and in the checkpoint header.
- **Canonical serialization:** sorted-key compact UTF-8 JSON with NFC strings, ISO-8601 UTC timestamps, decimals as strings, explicit nulls, per-type field whitelists, a schema version and domain-separation prefixes (`AURA-REC-v1`, `AURA-AUD-v1`, `AURA-CKP-v1`, `AURA-AUTH-v1`).
- **Signed record payload:**
  - identity: record type and public ID, patient public ID, **owner (doctor) public ID**, version number, action, previous MAC
  - authorship: author, timestamp, provenance
  - AI metadata: AI flags, AI draft and source versions
  - tombstone flag, schema version, the allowlisted clinical fields
  - for images, the full manifest (stored name, MIME, size, dimensions, SHA-256 of the stored bytes)
- **Verify before disclose:** views receive only verified objects. Records that fail verification, or whose ownership cannot be established, are **withheld** (quarantined), audited and made read-only. Quarantine is recomputed on every read and never trusted from a DB flag.
- **Audit chain:** `mac_n = HMAC(audit_key, prefix ‖ canonical(event_n) ‖ mac_{n-1})`. Each clinical mutation and its audit event commit in one transaction. Mutation events carry `(target, patient, owner, version_no, version-MAC digest)`, and image events also carry the content digest.
- **Checkpoints:**
  - Format: append-only JSONL in `AURA_CHECKPOINT_DIR`, each line chained and MAC'd with the checkpoint key.
  - Written after **every** clinical mutation and security event. Read events are checkpointed within 60 s.
  - At startup, the existing checkpoints are verified **before** a new one is written.
  - Crash recovery: commit happens before the checkpoint, so after a crash the DB can only be *ahead*. That state is accepted only if the extra events verify under the audit key. A torn final line is preserved in `recovery/` and removed via an atomic rewrite. Any other inconsistency → **integrity lockdown**.
- **Upload consistency:** stage file → fsync → atomic rename → DB transaction → checkpoint. A DB failure deletes the file. A crash leaves an *orphan file* that is unreferenced, unservable, reported by `verify`, and removed only by an explicit CLI command. A DB row can never reference a file that was not written.

### 3.1 Replay is not prevented by HMAC

An older version, an older image manifest or an older auth row keeps a **valid MAC** when copied back. HMAC proves *origin*, not *freshness*. Replay, deletion and rollback are detected by **reconciliation**:
- The verified audit chain is replayed into an expected state: every record's latest `version_no` and version-MAC digest, every image's digest, every user's credential version.
- That expected state is compared with the database and the file store.
- A replayed old version, a deleted record or history, or a missing or altered file → integrity failure.
- Truncating the audit chain to hide this is detected by the checkpoints.

### 3.2 Simultaneous database + checkpoint rollback

If an attacker restores an **older copy of both** the database and the checkpoint file (and uploads), the restored set is internally consistent. Every MAC verifies, because the attacker only copied files the application itself wrote. **This rollback is undetectable without keys and without any local trusted state.**

Mitigation: an **independently retained trusted checkpoint digest**. `python -m app.cli checkpoint-digest` [M3] prints the latest checkpoint MAC and sequence number. The operator records it **outside the machine** (paper, a separate device, a submitted report). `python -m app.cli verify --expect <digest>` confirms that this checkpoint still exists in the current chain. Without an externally retained digest, AURA can detect only partial rollbacks.

### 3.3 Authentication-state tampering

Database tampering is inside the claimed boundary, so authentication state is protected as well **[M2]**:
- **Users:** the security-relevant columns (`public_id`, username, email, password hash, `email_confirmed_at`, `credential_version`, created) are MAC'd with the session key under the `AURA-AUTH-v1` prefix. An invalid MAC means login is refused and the event is audited.
- **Sessions:** the immutable columns (token digest, user public ID, created, absolute expiry) are MAC'd. A forged session row inserted without the key is rejected.
- **Auth tokens:** `(digest, user, purpose, expiry)` is MAC'd, so forged reset or confirmation tokens are rejected.
- **Replay:** restoring an old user row (an old password hash) or un-revoking a session is detected by reconciliation against audited `PASSWORD_CHANGED` (credential version) and `SESSION_REVOKED` events.

Residual limits:
- Mutable timestamps (`last_seen_at`, `idle_expires_at`) are not signed. A DB attacker can extend idle lifetime, but not absolute lifetime.
- Whole-system rollback (§3.2) also rolls back authentication state.
- A key-holder can forge any of this.

## 4. Other residual risks

- Read-only audit events since the last checkpoint (≤ 60 s) can be truncated without detection.
- In-memory rate limits reset on restart (single process).
- The mail outbox (`instance/mail_outbox/`) contains live reset links. It is as sensitive as a mailbox and protected only by filesystem permissions.
- HTTP on loopback only. LAN exposure without TLS is unsupported.
- Model behaviour under prompt injection is probabilistic (see `docs/AI.md`).

## 5. Reporting

Integrity failures and security events are visible in each doctor's Sentinel view (scoped to them) and in `python -m app.cli verify` output (operator).
