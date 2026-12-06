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
| Malicious uploads | Magic-byte sniffing (JPEG/PNG only; filename and client MIME ignored), 5 MB upload limit (6 MB request limit → 413), header-checked ≤ 8192 px per side and ≤ 16.7 MP before decoding, Pillow decompression-bomb guard as error, single frame only, Pillow `verify` + full decode, EXIF orientation applied, pixels copied into a fresh image (all metadata dropped), re-encoded, ≤ 12 MB stored, random server names, private store outside `app/`, served only via owner-scoped route with SHA-256 check, `nosniff`, `no-store`; per-doctor upload rate limit (20 / 10 min) | [M4] |
| Information disclosure | Generic error pages; `no-store` caching; Server header `AURA`; tokens, passwords and raw usernames of failed logins never logged or audited (keyed pseudonyms instead) | [M1]/[M2] |
| Supply chain | Pinned Python deps (`pip-audit`: no known vulnerabilities); vendored front-end assets with SHA-256 manifest (test-verified, byte-exact via `.gitattributes`) | [M1]/[M2] |
| Data leakage via AI | Deterministic privacy gateway: external providers receive only verified records whose every signed version carries the CLI-only curated marker and whose content matches the pinned dataset; names, birth dates, IDs, images, free text and user-authored records are never sent; the same rules apply to every hosted provider (OpenAI, GroqCloud); fixed endpoints, per-provider model allowlists, strict schema output, no tools; ambient `OPENAI_*` SDK variables block the Groq provider; assessment refuses every external provider and key (`OPENAI_API_KEY`, `GROQ_API_KEY`) | [M5] |
| Prompt injection | No tools, functions, data access or write capability for the model; strict output schema; citation check; escaped output; drafts require physician approval with re-verification. Model instruction-following is probabilistic and **not** guaranteed (see `docs/AI.md`) | [M5] |
| AI cost abuse | Per-doctor rate limits, daily request and estimated-spend caps with concurrency-safe reservation, unknown usage charged in full, circuit breaker; estimates are not billing guarantees | [M5] |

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

### 3.7 Clinical records, image manifests and AI drafts [M3/M4/M5]

**Implemented for patients, the six clinical entry types and medical images.** One shared verifier (`records._verify_chain`) is used for all record types:

1. **SQL scope first:** the patient is selected joined to the current doctor; an entry is selected by `(patient_id, public_id)` of that verified patient.
2. **Chain:** every version must exist (count = `current_version_no`), be contiguous from 1, link `prev_mac` from the genesis value, carry the record key fingerprint and verify under `AURA-CLINICAL-VERSION-v1`.
3. **Bindings in every version:** record type and ID, patient public ID, owner public ID, author (= owner) and, for entries, `entry_type`.
4. **Current row = latest signed snapshot** (all typed fields, effective date, provenance, deletion state, patient and owner). Columns of other entry types must be NULL.
5. **Freshness:** `(current_version_no, sha256(latest MAC))` must equal the latest authenticated audit state (in-memory, rebuilt from the verified chain and checkpoints).
6. **Completeness:** each record's patient and owner association is also taken from authenticated audit events (`rt.record_links`). Patient pages and Sentinel count records that the audit state assigns to this patient or doctor but that are absent as missing.
7. **Images:** the manifest binds identity, patient, owner, stored name, MIME type, byte length, dimensions, SHA-256 of the stored bytes, caption, provenance, author, timestamp, version, previous MAC, action and deletion state. Content fields must not change between versions. Every disclosure (gallery, detail, file route, edit, delete, Sentinel, startup/`verify`) re-reads the file and checks length and SHA-256; the served bytes are the verified bytes.

What this detects (all test-covered): field tampering, foreign-column injection, entry-type changes, movement to another patient (same or another doctor), forged inserts (copied versions), missing versions, complete row+version deletion, replay of an older validly signed state, and tombstone resurrection (flag flip, or flag flip plus removal of the tombstone version).

Failure handling: the affected record is **withheld** (404 for direct access; on the patient page it is omitted and a "record incomplete" danger alert with the withheld count replaces any reassuring empty state), an `INTEGRITY_FAILURE` audit event is written once per object per process, and the record cannot be edited or deleted (nothing is re-signed). Startup and `python -m app.cli verify` report `clinical_integrity_failure` and `missing_row` findings. Patient tombstones hide all child entries.

Writes: patient check → entry verification → expected-version check → validation → current row + signed version + audit event in one transaction → checkpoint. A failure before commit rolls everything back; a checkpoint failure after commit returns the uncertain-outcome 503 and enters lockdown.

Image detection (all test-covered): modified bytes, a different valid image swapped in, missing files, modified manifest or row fields, missing versions, missing records, movement to another patient or doctor, replay of an older manifest and deleted-image resurrection.

Limits: the threat boundary of §1 and §3.6 applies (key holders and simultaneous rollback of database, checkpoints **and the upload store**). A withheld entry's section cannot be determined reliably once its type column may be forged, so the alert is shown at patient level. Image verification hashes whole files on every view, which is fine at prototype scale but costs I/O. Orphan files from a failed commit stay on disk until the operator reviews them; they are never reachable over HTTP (files are only served by looking up a verified record).

**AI drafts (M5).** Drafts use the same chain: owner, patient, author, status, content, provider, model, source versions and expiry are signed; the row's status and expiry must equal the latest version and the audited state. Status, expiry, version and patient-association tampering are detected (tested), and the draft is withheld and cannot be approved. Approval re-verifies the patient, the draft and every cited source version inside one transaction, claims the draft with a single-row conditional update, and writes an ordinary signed note (`provenance='ai-assisted'`, draft ID, provider, model and sources signed). Concurrent approvals produce exactly one note.

**CLI seeder boundary (reviewed in M4, extended in M5).** The seeder also writes a signed curated-dataset marker; `records._curated_marker` ignores it whenever a request context exists. This marker is a privacy control (external-inference eligibility), so the "operator context is CLI-only" property is security-relevant and tested. `records.operator_seed_context()` is honoured only when there is **no** Flask request context; inside any HTTP request the session check always applies, whatever the query string, headers, cookies or form fields say (tested). It still requires a verified (MAC + audited state) and confirmed doctor, and uses the normal validation, signing, audit and checkpoint path. Every clinical audit event carries `details.channel` = `web` or `operator-cli`; Sentinel shows CLI events with an "Operator CLI" tag. The audit actor is the doctor whose records were seeded.

## 4. Other residual risks

- In-memory rate limits reset on restart (single Waitress process, enforced by `.server.lock`).
- Session renewal is restricted to an explicit server-side allowlist of document endpoints and requires `Sec-Fetch-Mode: navigate`; requests without this browser signal do not renew. A non-browser client can forge that signal, so HTTP alone cannot distinguish a forged navigation from automation. Browsers that omit it must sign in again after idle expiry.
- The mail outbox (`instance/mail_outbox/`) contains live confirmation and reset links. It is as sensitive as a mailbox, is never served, and is protected only by filesystem permissions.
- The development-only demo inbox (`instance/demo_inbox/`, `DEMO_INBOX_ENABLED`, refused by the assessment configuration) holds readable `.txt` copies of the same links, in one sub-folder per installation (`port-<port>_install-<id8>`). It does not bypass anything: tokens still expire, are single use, and confirmation and reset still need the CSRF-protected POST on the linked page. Its contents are never logged; the `open-link` CLI prints the file path, not the token. It is git-ignored, never served, and protected only by filesystem permissions (restrict it to the operator with `icacls`; see README).
- Confirmation and reset tokens appear in the URL path of the emailed link, so they can end up in browser history. They are single-use and short-lived, the confirmation page needs a POST, `Referrer-Policy: no-referrer` applies, and there is no access logging.
- HTTP on loopback only. LAN exposure without TLS is unsupported.
- Model behaviour under prompt injection is probabilistic (see `docs/AI.md`). Application controls limit what injected text can do (no tools, no data access, no writes, validated and escaped output), not whether the model is misled.
- AI budget counters (`ai_budget`) are unsigned; a host-level attacker could reset them. Provider-side spending limits and not deploying a key remain the real controls.
- The FakeProvider's free-text matching is keyword-based demonstration logic, not language understanding.
- AURA is designed with GDPR principles in mind (minimization, privacy by default, integrity, accountability) but is an educational prototype, not a certified GDPR-compliant product. It has no data-subject-rights tooling, DPIA, processor agreements or retention policies.

## 5. Reporting

- **Doctors:** see their own security events on *Sessions & activity* and in **AURA Sentinel** (record verification status, withheld/missing records by ID and reason, filterable activity). Events are MAC-verified before display; unverifiable events are shown without details. Other users' events and global audit contents are never shown.
- **Operators:** run `python -m app.cli verify` (exit 1 on findings).
- **Lockdown:** shown as a banner on every page.
