# Security — threat model, controls and limits

Status legend: **[M1]/[M2]** implemented and tested in that milestone · **[Mn]** planned.

## 1. Adversary and boundary

- **Primary adversary:** an *authenticated* doctor (self-registration is open). They use scanners and AI assistants, may have the source code, and access the app over HTTP on the machine where it runs.
- **Secondary adversary (tamper detection):** someone who can read and modify the SQLite file, the upload store and the checkpoint file, **but cannot read the key directory**. This boundary covers clinical records **and authentication state** (users, sessions, tokens).
- **Out of scope:** an unrestricted host administrator, or anyone who can read `AURA_KEY_DIR`. Such a person can forge every MAC, roll back every file and impersonate any user. **AURA does not and cannot protect against this.**
- **Not encrypted at rest:** the database is not encrypted at rest. Rely on Windows BitLocker.

## 2. Controls

| Threat | Control | Status |
|---|---|---|
| Unauthenticated access | Deny-by-default guard with an explicit `PUBLIC_ENDPOINTS` allowlist; identity only from a valid server-side session | [M1]/[M2] |
| Cross-doctor access (IDOR) | `services/access.py` chokepoint, owner filter in SQL, signed owner re-check, 404 for foreign or missing resources, UUID public IDs. Entries are looked up only by `(owned patient id, entry public id)`, so another patient's entry ID under this patient's URL is 404. Denials are audited (`PATIENT_ACCESS_DENIED`, `ENTRY_ACCESS_DENIED`). Session revocation is scoped to the owning user | [M3] ([M2] for sessions) |
| XSS | Jinja autoescape; `\|safe`/`Markup` banned (test-enforced); strict CSP with no inline script or style | [M1] |
| CSRF | Flask-WTF on POST/PUT/PATCH/DELETE globally, no exemptions. Safe methods never perform user-requested business-state changes; incidental security verification, auditing and bounded session renewal on qualifying GETs are permitted. Logout, email confirmation, revocation and password changes are POST + CSRF | [M1]/[M2] |
| Clickjacking | `frame-ancestors 'none'`, `X-Frame-Options: DENY` | [M1] |
| SQL injection | SQLAlchemy ORM / bound parameters only (test-enforced grep) | [M2] |
| Credential guessing | Argon2id (argon2-cffi Type.ID, t=3, m=64 MiB, p=4); 15–256 characters with passphrases, Unicode (NFKC) and paste allowed; local blocklist and personal-information checks; limits of 5 attempts/min/IP and 20 attempts/h/account, including unknown usernames and successful attempts. The in-memory limiter rejects new buckets at capacity without evicting active ones. | [M2] |
| Account enumeration | Identical response and Argon2 work for unknown username vs wrong password; forgot-password and resend responses identical; duplicate usernames and emails receive the normal "check your email" redirect. Duplicate email sends an owner notice. | [M2] |
| Session theft or fixation | 256-bit random token in `aura_sid` (HttpOnly, SameSite=Lax, `Secure` + `__Host-` with TLS); DB stores only its SHA-256 digest; new token on every login; a presented old token is revoked; attacker-planted tokens are never adopted; idle (30 min, sliding) and absolute (8 h, signed) expiry enforced server-side | [M2] |
| Session revocation | Logout, "sign out other sessions", per-session revoke; password change or reset revokes **all** sessions. Sessions are also bound to the user's `credential_version` | [M2] |
| Token reuse or races | Confirmation (24 h) and reset (30 min) tokens: 256-bit, digest stored, single use, consumed under the writer lock **and** by a conditional `UPDATE … WHERE consumed_at IS NULL AND superseded_at IS NULL AND state_version=? AND row_mac=?` that must affect exactly 1 row, in the same transaction as the effect; new tokens supersede old ones; tokens bound to `credential_version`; max 3 per account per hour | [M2] |
| Email link poisoning | Links built from the fixed `AURA_BASE_URL`, never the Host header | [M2] |
| Open redirect | `next` must be a local path matching a GET route, not an auth endpoint, with no scheme, host, `//`, `\` or control characters | [M2] |
| Mass assignment | Explicit WTForms field allowlists; services take individual typed values; identity, verification and version fields are server-set. Clinical entries: the route reads only the registry fields of the entry type; `validate_entry` rejects any other key; `patient_id`, `entry_type`, `provenance`, `is_deleted`, `current_version_no` are server-set | [M2]/[M3] |
| Malicious uploads | JPEG/PNG allowlist, 5 MB and pixel limits, Pillow verify + re-encode, random names, private store, nosniff | [M4] |
| Information disclosure | Generic error pages; `no-store` caching; Server header `AURA`; tokens, passwords and raw usernames of failed logins never logged or audited (keyed pseudonyms instead) | [M1]/[M2] |
| Supply chain | Pinned Python deps (`pip-audit`: no known vulnerabilities); vendored front-end assets with SHA-256 manifest (test-verified, byte-exact via `.gitattributes`) | [M1]/[M2] |
| Prompt injection / data leakage via AI | See `docs/AI.md` | [M5] |

Security headers on every response **[M1]**:
- `Content-Security-Policy: default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'`
- `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Cross-Origin-Opener-Policy: same-origin`, `Cross-Origin-Resource-Policy: same-origin`
- `Permissions-Policy` disabling camera, microphone, geolocation, payment and USB
- `Cache-Control: no-store` on HTML responses

`img-src data:` is approved only for Tabler's CSS form-control icons.

## 3. Integrity architecture

### 3.1 Keys [M1/M2]

There are four independent 32-byte keys in `AURA_KEY_DIR`:

| Key | Purpose |
|---|---|
| `session` | Authentication-state MACs (users, sessions, tokens). Flask's cookie secret is *derived* from it under its own label |
| `record` | Clinical records (from M3) |
| `audit` | Audit chain, installation metadata, log pseudonyms (derived sub-key) |
| `checkpoint` | Checkpoint file |

Key handling:
- Keys are created only by `python -m app.cli init-keys`.
- A missing, malformed, duplicated **or mismatched** key (fingerprints are stored in `installation_meta`) makes the app refuse to start.
- Keys are never generated at runtime.

### 3.2 Canonical form and MACs [M2]

Format:
- Sorted-key compact UTF-8 JSON with NFC strings, integers, booleans and explicit nulls.
- Floats are rejected.
- Timestamps are fixed-width ISO-8601 UTC strings.

MACs:
- `mac = HMAC-SHA256(key, label + "\n" + canonical(payload))`.
- Labels: `AURA-AUTH-USER-v1`, `AURA-AUTH-SESSION-v1`, `AURA-AUTH-TOKEN-v1`, `AURA-AUD-v1`, `AURA-CKP-v1`, `AURA-CKP-HDR-v1`, `AURA-META-v1`, `AURA-FLASK-SECRET-v1`, `AURA-LOG-PSEUDONYM-v1`.
- No custom cryptography is used.

### 3.3 Authentication-state integrity [M2]

**Signed fields per row type:**
- **users:** public ID, username, email, full name, specialty, password hash, `email_confirmed_at`, `credential_version`, `state_version`, `created_at`.
- **user_sessions:** public ID, owning user's public ID, token digest, `credential_version`, created, last activity, idle and absolute expiry, `revoked_at`, `revoke_reason`, `state_version`.
- **auth_tokens:** public ID, owning user's public ID, purpose, token digest, `credential_version`, created, expiry, `consumed_at`, `superseded_at`, `state_version`.

**How a change is recorded:** every signed change increments `state_version` and appends an audit event carrying `(target, version_no, sha256(row_mac))`.

**A row is trusted only if both hold:**
1. Its MAC verifies. This detects modification, forged inserts, and moving a session or token to another user.
2. `(state_version, sha256(row_mac))` equals the expected state.

The expected state is held **in memory**. It is built at startup from the fully verified audit chain and checkpoints, and updated after each committed write by this process. If the database head or checkpoint file changes outside the process, the next request rebuilds it after full re-verification. Because the authority is never a database lookup an attacker could also edit, replay of an older, validly signed row is detected: an old password hash, an un-revoked session, or an un-consumed token.

**Failures fail closed:**
- The row is refused (no session, no login, no token use).
- An `INTEGRITY_FAILURE` audit event is written, once per object per process.
- A row is **never re-signed without first being verified**. Re-signing an unverified row would launder tampering.

**Deletion** of users, sessions or tokens is detected by startup and `verify` reconciliation (`missing_row`). A deleted account is unusable anyway.

**Residual limits:**
- `user_agent` is unsigned operational metadata. Session MACs created before the idle fields were signed no longer verify and are not re-signed. The documented greenfield compatibility path is a separate fresh installation, with new accounts; the old installation and history are preserved, not migrated.
- Whole-set rollback (§3.6) also rolls back authentication state.
- A key holder can forge everything.

### 3.4 Audit chain [M2, reused by M3]

- `mac_n = HMAC(audit_key, AURA-AUD-v1, canonical(event_n with seq and prev_mac))`, starting from a genesis value of 64 zeros.
- The table is append-only, enforced by SQLite triggers (defence in depth) and by MAC verification (the real control).
- **All writes go through `services/transactions.audited_write`:** writer lock → fresh transaction → head/checkpoint consistency check → mutations + audit events → commit → checkpoint. A write without an audit event is refused.
- `maintenance_write` is reserved for documented unsigned operational columns; idle renewal uses audited writes.

### 3.5 Checkpoints [M2]

- **Format:** `AURA_CHECKPOINT_DIR/audit_checkpoints.jsonl`. A header (install ID, key fingerprints, MAC) is followed by one chained, MAC'd entry **per audit event**, appended with fsync after commit.
- **Startup:** existing checkpoints are fully verified before anything new is written.

Crash recovery:

| State | Action |
|---|---|
| Checkpoint seq == DB head, MACs match | Proceed |
| DB ahead and the extra events verify under the audit key | Append the missing checkpoints and audit `CHECKPOINT_RECOVERED` (crash between commit and checkpoint) |
| Final line without a newline (torn write) | Preserve the fragment in `recovery/torn-*.txt`, rewrite atomically (temp + `os.replace`), continue |
| Checkpoint ahead of the DB, MAC mismatch, chain break, malformed middle line, bad header, missing file, invalid meta | **Integrity lockdown**: all writes (including sign-in) refused with 503, a banner shown, `verify` reports details. Never auto-repaired, never re-initialized |

### 3.6 Replay, deletion and rollback — what HMAC does *not* do

HMAC proves origin, not freshness. Freshness comes from reconciliation against the authenticated audit state (§3.3), plus checkpoints that protect the audit chain from truncation.

**Simultaneous rollback of the database and the checkpoint file is undetectable without keys.** An attacker who restores an older copy of *both* files (copied from the machine earlier) presents a fully consistent, validly signed older state. Mitigation: the operator runs `python -m app.cli checkpoint-digest` and keeps the printed digest **outside the machine** (paper, another device, a submitted report). `python -m app.cli verify --expect <digest>` then fails if that checkpoint is no longer in the chain. This limit is demonstrated by `tests/test_m2_integrity.py::test_whole_set_rollback_needs_external_digest`.

### 3.7 Clinical records [M3; images M4]

**Implemented for patients and the six clinical entry types.** One shared verifier (`records._verify_chain`) is used for both record types:

1. **SQL scope first:** the patient is selected joined to the current doctor; an entry is selected by `(patient_id, public_id)` of that verified patient.
2. **Chain:** every version must exist (count = `current_version_no`), be contiguous from 1, link `prev_mac` from the genesis value, carry the record key fingerprint and verify under `AURA-CLINICAL-VERSION-v1`.
3. **Bindings in every version:** record type and ID, patient public ID, owner public ID, author (= owner) and, for entries, `entry_type`.
4. **Current row = latest signed snapshot** (all typed fields, effective date, provenance, deletion state, patient and owner). Columns of other entry types must be NULL.
5. **Freshness:** `(current_version_no, sha256(latest MAC))` must equal the latest authenticated audit state (in-memory, rebuilt from the verified chain and checkpoints).
6. **Completeness:** each entry's patient association is also taken from authenticated audit events (`rt.entry_parents`). When a patient page is assembled, entries that the audit state assigns to this patient but that are absent are counted as missing.

What this detects (all test-covered): field tampering, foreign-column injection, entry-type changes, movement to another patient (same or another doctor), forged inserts (copied versions), missing versions, complete row+version deletion, replay of an older validly signed state, and tombstone resurrection (flag flip, or flag flip plus removal of the tombstone version).

Failure handling: the affected record is **withheld** (404 for direct access; on the patient page it is omitted and a "record incomplete" danger alert with the withheld count replaces any reassuring empty state), an `INTEGRITY_FAILURE` audit event is written once per object per process, and the record cannot be edited or deleted (nothing is re-signed). Startup and `python -m app.cli verify` report `clinical_integrity_failure` and `missing_row` findings. Patient tombstones hide all child entries.

Writes: patient check → entry verification → expected-version check → validation → current row + signed version + audit event in one transaction → checkpoint. A failure before commit rolls everything back; a checkpoint failure after commit returns the uncertain-outcome 503 and enters lockdown.

Limits: the threat boundary of §1 and §3.6 applies (key holders and simultaneous rollback of database and checkpoints). A withheld entry's section cannot be determined reliably once its type column may be forged, so the alert is shown at patient level. The demo seeder (`seed-demo`) writes without an HTTP session through an explicit operator context; the audit actor is the doctor and the provenance (`curated-demo-v1`) is in the signed payload. Medical image manifests remain M4.

## 4. Other residual risks

- In-memory rate limits reset on restart (single Waitress process, enforced by `.server.lock`).
- Session renewal is restricted to an explicit server-side allowlist of document endpoints and requires `Sec-Fetch-Mode: navigate`; requests without this browser signal do not renew. A non-browser client can forge that signal, so HTTP alone cannot distinguish a forged navigation from automation. Browsers that omit it must sign in again after idle expiry.
- The mail outbox (`instance/mail_outbox/`) contains live confirmation and reset links. It is as sensitive as a mailbox, is never served, and is protected only by filesystem permissions.
- Confirmation and reset tokens appear in the URL path of the emailed link, so they can end up in browser history. They are single-use and short-lived, the confirmation page needs a POST, `Referrer-Policy: no-referrer` applies, and there is no access logging.
- HTTP on loopback only. LAN exposure without TLS is unsupported.
- Model behaviour under prompt injection is probabilistic (see `docs/AI.md`).

## 5. Reporting

- **Doctors:** see their own security events on *Sessions & activity*. Events are MAC-verified before display.
- **Operators:** run `python -m app.cli verify` (exit 1 on findings).
- **Lockdown:** shown as a banner on every page.
