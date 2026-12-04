# AURA Intelligence — AI architecture (Milestone 5, implemented)

AURA Intelligence is a **constrained, patient-scoped assistant, not an autonomous agent**. It is optional: the core EHR works fully when every AI provider is unavailable.

AURA is an educational prototype designed **with GDPR principles in mind** (data minimization, purpose limitation, privacy by default, integrity, accountability through audit). It is **not** a certified GDPR-compliant or medical-device-grade healthcare product and must only hold fictional data.

## Release strategy (project decision, 3 Dec 2026)

**Live OpenAI inference is a temporary presentation feature.** It will be used only for the university demonstration (7 Dec 2026), only with records seeded from the pinned curated fictional dataset, and only on a separate development installation. External inference stays **disabled by default**, and the assessment configuration refuses to start with a key, a non-fake provider or external inference enabled.

After the presentation, a separate **security-assessment release** removes the external-inference attack surface. Until then the integration is kept, with its privacy gateway and synthetic-data restrictions unchanged.

**Isolation as implemented:**
- All OpenAI-specific code is in `app/services/ai/openai_provider.py`. Only `providers.build_provider` imports it, and only when `AI_PROVIDER=openai` with `AI_EXTERNAL_ENABLED=true`.
- With the default configuration neither the adapter nor the `openai` SDK is imported. This is regression-tested in `test_core_app_does_not_load_the_openai_adapter_or_sdk`.
- Clinical and Sentinel never call a provider. Their only links to Intelligence are verifying signed `ai_draft` records (integrity, required while drafts exist) and two navigation links.
- Completeness checks live in `app/services/quality.py`, outside the AI package, so they survive the removal.

**Removal checklist for the assessment release** (separate branch and commit, then run the full suite and the route sweep):

| Remove | Where |
|---|---|
| OpenAI adapter | delete `app/services/ai/openai_provider.py`; in `providers.build_provider`, drop the `openai` branch (so `AI_PROVIDER` accepts only `fake`) |
| SDK and transitive pins | `requirements.txt`: `openai`, `anyio`, `annotated-types`, `h11`, `httpcore2`, `httpx2`, `jiter`, `pydantic`, `pydantic_core`, `sniffio`, `truststore`, `typing-inspection`; then `pip-audit` / `pip check` |
| Configuration and credentials | `app/config.py`: `OPENAI_API_KEY`, `AI_OPENAI_MODEL`, `AI_EXTERNAL_ENABLED` (or keep it as a hard `False`), `AI_DAILY_*`, `AI_PRICE_*`; `.env.example` AI lines; delete any local `.env` key |
| External-only logic | `services/ai/budget.py` and the `ai_budget` table (schema bump, fresh install); `services/ai/eligibility.py` and the curated marker checks; the external branches in `gateway.py` (eligibility refusal, budget, circuit breaker) |
| Tests | the external-provider tests in `tests/test_m5_intelligence.py` (`external` fixture, Recorder, budget, endpoint, model); keep the privacy tests that still apply |
| Docs | this file, SECURITY.md (AI rows), FRONTEND_CONTRACT.md (external notes), README |

**Final decision (project lead, 3 Dec 2026): option B.** Intelligence will be removed **entirely** from the security-assessment release after the presentation. `app/services/quality.py` (deterministic completeness checks) remains; it is already used by the dashboard independently of Intelligence. The removal is **not** implemented yet. Since M6, Sentinel's and startup verification's draft checks tolerate a missing AI package (`ImportError` is skipped), and the dashboard, timeline and trends import nothing from Intelligence (tested).

**Options considered:**
- **A — keep FakeProvider-only Intelligence.** No network or external surface. Briefing, Q&A and drafts stay as clearly labelled deterministic demonstration features. Draft approval stays a real write path that assessors can test, protected by CSRF, signed state and re-verification.
- **B — remove Intelligence entirely.**
  - Delete `app/intelligence/`, `app/services/ai/` and `app/templates/intelligence/`.
  - Remove the blueprint registration in `app/__init__.py`, the session-renewal endpoints in `security/sessions.py`, the sidebar and patient-page links, and the `intelligence` Sentinel category.
  - Remove `ai_draft` handling in `verification.py`, `access.verify_doctor_records` and the Sentinel template, plus the `AIDraft` model (schema bump).
  - Re-surface `services/quality.py` on the patient page if it is still wanted.
  - Signed notes already created with `provenance='ai-assisted'` remain valid clinical records.

The curated-dataset marker written by the seeder is harmless after removal: it is only an extra signed field.

## Components

```
route (app/intelligence) ──► services/ai/gateway.py  (the only path to a provider)
                               ├─ session + owner check
                               ├─ provider from server config (providers.build_provider)
                               ├─ task parameter validation (curated questions / structured draft selections)
                               ├─ per-doctor rate limits
                               ├─ prepare(): owner-scoped SQL → verify patient + every entry → count withheld/missing
                               ├─ eligibility.py (external only) → exclude ineligible records / refuse ineligible patient
                               ├─ build_payload(): minimized JSON, local aliases, size limits
                               ├─ budget.py reservation + circuit breaker (external only)
                               ├─ provider.generate()  — no tools, no functions, timeout
                               ├─ schemas.validate() + citation check against this request's sources
                               └─ AI_REQUEST audit event (no clinical content)
drafts.py ──► signed ai_draft versions; approval ──► records.insert_entry_in_tx (the normal clinical write path)
services/quality.py ──► deterministic completeness checks (no LLM, independent of the AI package)
```

| Provider | Behaviour |
|---|---|
| `FakeProvider` (default, `AI_PROVIDER=fake`) | Offline and deterministic: fills templates from the context. Every output is labelled **"Deterministic demonstration output — not AI"**. Used by all automated tests and for the security assessment. Local, so free-text questions are allowed. |
| `OpenAIProvider` (`AI_PROVIDER=openai` **and** `AI_EXTERNAL_ENABLED=true`; temporary, `services/ai/openai_provider.py`) | Official `openai` SDK 3.63.0. `base_url` fixed in code to `https://api.openai.com/v1` and re-checked (so `OPENAI_BASE_URL` in the environment is ignored). Model from a code allowlist: `gpt-5-mini` (default), `gpt-5-nano`, `gpt-5`. Chat Completions with a strict `json_schema` response format, `max_completion_tokens` 2000, timeout 20 s, 1 SDK retry. No `tools`/`functions` parameter is ever sent. |
| `LocalProvider` | Interface placeholder only (not implemented, not selectable). A future local model would be non-external, so the privacy gateway would allow it free text and user-authored data without code changes elsewhere. |

The endpoint, model and key are never configurable from the UI or request data. An invalid model, a missing key or `AI_EXTERNAL_ENABLED=false` make the provider **unavailable** (shown in the UI); the app still starts and works.

## External-inference eligibility (privacy gateway)

The decision is made by application code (`services/ai/eligibility.py`), never by a prompt. A record may be sent externally only if **all** hold:

1. The in-code curated dataset (`services/demo_seed.PATIENTS`) hashes to the pinned `DATASET_SHA256`.
2. **Every** signed version of the record carries the curated marker `{dataset, item}`. Only the operator seeding CLI can add it: `records._curated_marker` ignores it whenever a Flask request context exists, so no HTTP input can set it. It is covered by the record-key MAC, so database edits cannot add, change or move it.
3. The latest signed content (patient: name + birth date; entry: type, date, fields, deletion state) hashes to exactly the pinned dataset item named by the marker.
4. The signed provenance is `curated-demo-v1`.

Consequences, all regression-tested:
- User-created patients are refused, **even with byte-identical curated content**.
- User-authored entries on a curated patient are excluded, and the exclusion is disclosed as "incomplete record".
- **Any browser edit** of a curated patient or entry creates an unmarked version and resets provenance to `user`, so eligibility is lost permanently, even if the content is unchanged.
- AI-assisted notes, images, tombstoned records and tampered or withheld records are never eligible.

## Data minimization (what the provider receives)

```json
{"task": "briefing",
 "patient": {"age_years": 68, "record_complete": true},
 "sources": [{"ref": "S1", "type": "problem", "date": "2019-08-21", "fields": {"condition_name": "...", "...": "..."}}],
 "known_gaps": ["No vital signs are recorded."],
 "question": "allergies", "question_text": "What allergies are documented?"}
```

Never sent: names, birth dates (age only), internal UUIDs (local aliases `S1..Sn` are mapped back server-side), images, other patients, account data, keys, secrets, tombstoned or unverified records.

Limits: ≤ 10 most recent records per type; ≤ 600 characters per field; ≤ 12,000 characters total (oldest dropped, disclosed as incomplete). External Q&A uses six curated questions. Free text (≤ 300 characters) is accepted only by non-external providers. External drafts use structured selections only: draft type, plus an encounter chosen from verified, eligible records.

## Tasks

| Task | Output schema (validated in-app) |
|---|---|
| Briefing | `status` ∈ {ok, insufficient_data}; ≤ 30 `items` {`section` ∈ conditions/medications/allergies/vitals/encounters/gaps, `text` ≤ 300, `sources` ≤ 8 aliases} |
| Q&A | `status` ∈ {answered, not_in_record, incomplete_record}; ≤ 12 `items` {`text` ≤ 300, `sources`} |
| Draft | `title` ≤ 160; ≤ 8 `sections` {`heading` ≤ 80, `text` ≤ 1500, `sources`} |

Raw output > 16 KB, non-JSON output, unknown keys, wrong types, unknown enum values and oversized strings or arrays are all rejected. Nothing is rendered and a failure is audited. Each cited alias must belong to this request's source set; otherwise the item is shown marked **"Unsupported citation"**, and a statement with no valid source is marked **"No supporting source"**. The UI states that **a valid citation does not prove a statement is correct**. All output is rendered as escaped text.

"Not in record" and "incomplete record" responses are shown as such; absence is never presented as a negative clinical finding. Completeness checks (`services/quality.py`) are deterministic documentation hints: missing allergy or medication documentation, no or old vitals, no blood pressure, duplicate active medications, encounters without observations, incomplete record. They are not clinical decision support.

## Budget, rate and failure controls

| Control | Value / behaviour |
|---|---|
| Rate | 10 requests/min and 50/day per doctor (all providers) |
| Daily caps (external) | `AI_DAILY_REQUEST_CAP` (default 200) and `AI_DAILY_BUDGET_USD` (default 1.00) |
| Reservation | Conditional `UPDATE ai_budget … WHERE requests < cap AND spent + reserved + estimate <= cap` must affect exactly 1 row (concurrency-tested) |
| Estimate | (input characters / 3 + 2000 output tokens) × `AI_PRICE_PER_1M_TOKENS_USD` (default 15.00, a conservative upper bound to adjust to the operator's model price) |
| Settlement | Actual tokens × price (never above the reservation); **unknown usage (timeout or error) is charged at the full reservation** |
| Circuit breaker | 3 provider failures in 5 min pause external requests |
| Timeout | 20 s, 1 retry (SDK) |

The cap uses *estimated* cost, so it is an application safeguard and **not a guaranteed billing limit**. OpenAI budget alerts are notifications, not hard limits. The only guaranteed control is having no key present, which is enforced for the assessment configuration (startup refuses a key, `AI_PROVIDER≠fake` or external inference).

## Drafts and approval

A draft is authenticated state: signed `ai_draft` versions in `record_versions` bind owner, patient, author, status, title, body, provider, model, demo flag, expiry, unsupported aliases and **the exact cited source versions** (plus the patient version). The `ai_drafts` row's status and expiry must match the latest signed version and the audited state, so database edits that approve, extend, move or re-version a draft are detected and the draft is withheld.

- Drafts expire after 24 h. They can be edited (new signed version) and rejected.
- **Approval** (`POST`, CSRF, explicit "I have reviewed…" confirmation) runs in one audited transaction:
  1. Verify the session, owner and patient, then the draft.
  2. Check the draft is pending, unexpired and at the expected version; otherwise 409.
  3. Check that every cited source is still the current, verified, non-deleted version; otherwise 409.
  4. Claim the draft with a conditional `UPDATE … WHERE status='pending' AND current_version_no=?`, which must affect exactly 1 row (concurrent approval yields exactly one note).
  5. Create an ordinary signed clinical note through `records.insert_entry_in_tx`, with provenance `ai-assisted` and `{draft, provider, model, demo, sources}` in its signed payload.
  6. Write the approved draft version, then audit and checkpoint.
- Drafts never become records automatically. The AI can never write: only an approving physician's HTTP request can.

## Two kinds of claims

- **Application-enforced (deterministic, tested):**
  - eligibility and minimization
  - no tools or function calling
  - context built server-side from verified, owned records; the provider has no SQL, shell, file, network or credential capability
  - no autonomous writes
  - schema and citation validation, escaped output
  - limits, budget reservation, audit
- **Model behaviour (probabilistic, not guaranteed):** whether a real model follows the instructions (cites correctly, ignores instructions embedded in record text, avoids inventing facts). Prompt wording, JSON delimiting and these tests **do not prove prompt-injection immunity**. Injected text can at most influence the displayed, validated, escaped output of the doctor's own request, which is clearly labelled unverified and cannot change data.

## Enabling real OpenAI inference locally (development only, fictional data)

1. Use a **separate development installation**, never the assessment machine. Set a provider-side spending limit or alert too (a notification, not a hard limit).
2. Confirm on OpenAI's models page that the chosen allowlisted model is available.
3. Set in `.env` (never commit it):
   ```
   AURA_ENV=development
   AI_PROVIDER=openai
   AI_EXTERNAL_ENABLED=true
   OPENAI_API_KEY=sk-...
   AI_OPENAI_MODEL=gpt-5-mini
   AI_DAILY_BUDGET_USD=0.50
   AI_DAILY_REQUEST_CAP=50
   AI_PRICE_PER_1M_TOKENS_USD=15.00
   ```
4. Restart, register a doctor, run `python -m app.cli seed-demo --username <doctor>`, open a seeded patient → *AURA Intelligence*. The status card shows the external provider and "Curated demonstration patient". User-created patients show "Not eligible".
5. Remove the key (or set `AI_EXTERNAL_ENABLED=false`) afterwards.

No paid calls were made during development or testing. The OpenAI adapter is tested against a recording fake of the SDK client, not the live API.
