# AURA Intelligence — AI architecture (Milestone 5, implemented)

AURA Intelligence is a **constrained, patient-scoped assistant, not an autonomous agent**. It is optional: the core EHR works fully when every AI provider is unavailable.

AURA is an educational prototype designed **with GDPR principles in mind** (data minimization, purpose limitation, privacy by default, integrity, accountability through audit). It is **not** a certified GDPR-compliant or medical-device-grade healthcare product and must only hold fictional data.

## Release strategy (project decision, 3 Dec 2026)

**Live hosted inference is a temporary presentation feature.** It will be used only for the university demonstration (7 Dec 2026), only with records seeded from the pinned curated fictional dataset, and only on a separate development installation. Two hosted providers are implemented: **GroqCloud** (open-weight models; the provider selected for the demonstration, added 6 Dec 2026) and OpenAI. External inference stays **disabled by default**. The assessment configuration refuses to start with any external provider, with external inference enabled, or with any external AI key (`OPENAI_API_KEY`, `GROQ_API_KEY`).

After the presentation, a separate **security-assessment release** removes the external-inference attack surface. Until then the integration is kept, with its privacy gateway and synthetic-data restrictions unchanged.

**Isolation as implemented:**
- Hosted-provider code is in three files: `app/services/ai/openai_compat.py` (shared OpenAI-compatible Chat Completions adapter), `openai_provider.py` and `groq_provider.py` (endpoint, model allowlist and per-model options). Only `providers.build_provider` imports them, and only when `AI_PROVIDER` is `openai` or `groq` with `AI_EXTERNAL_ENABLED=true`.
- With the default configuration no adapter and no `openai` SDK is imported. This is regression-tested in `test_core_app_does_not_load_the_openai_adapter_or_sdk` and `test_default_app_loads_no_external_adapter_or_sdk`.
- Clinical and Sentinel never call a provider. Their only links to Intelligence are verifying signed `ai_draft` records (integrity, required while drafts exist) and two navigation links.
- Completeness checks live in `app/services/quality.py`, outside the AI package, so they survive the removal.

**Removal checklist for the assessment release** (separate branch and commit, then run the full suite and the route sweep):

| Remove | Where |
|---|---|
| Hosted adapters | delete `app/services/ai/openai_compat.py`, `openai_provider.py` and `groq_provider.py`; in `providers.build_provider`, drop the external branch and `EXTERNAL_PROVIDERS` (so `AI_PROVIDER` accepts only `fake`) |
| SDK and transitive pins | `requirements.txt`: `openai`, `anyio`, `annotated-types`, `h11`, `httpcore2`, `httpx2`, `jiter`, `pydantic`, `pydantic_core`, `sniffio`, `truststore`, `typing-inspection`; then `pip-audit` / `pip check` |
| Configuration and credentials | `app/config.py`: `OPENAI_API_KEY`, `AI_OPENAI_MODEL`, `GROQ_API_KEY`, `AI_GROQ_MODEL`, `AI_EXTERNAL_ENABLED` (or keep it as a hard `False`), `AI_DAILY_*`, `AI_PRICE_*`; `.env.example` AI lines; delete any local `.env` key and revoke the demonstration keys in the provider consoles |
| External-only logic | `services/ai/budget.py` and the `ai_budget` table (schema bump, fresh install); `services/ai/eligibility.py` and the curated marker checks; the external branches in `gateway.py` (eligibility refusal, budget, circuit breaker) |
| Tests | the external-provider tests in `tests/test_m5_intelligence.py` (`external` fixture, Recorder, budget, endpoint, model) and `tests/test_ai_groq.py`; keep the privacy tests that still apply |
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
| `GroqProvider` (`AI_PROVIDER=groq` **and** `AI_EXTERNAL_ENABLED=true`; temporary, `services/ai/groq_provider.py`) | **Hosted** open-weight models on GroqCloud, through the same pinned `openai` SDK and the shared adapter. Not a local model. `base_url` fixed in code to `https://api.groq.com/openai/v1` and re-checked. Model allowlist: `openai/gpt-oss-120b` (default) and `qwen/qwen3.8-27b` (only when set explicitly). Separate key `GROQ_API_KEY` (the OpenAI key is never passed to it). Strict `json_schema`, `max_completion_tokens` 2000, timeout 20 s, **0 SDK retries**. Details in "GroqCloud" below. |
| `LocalProvider` | Interface placeholder only (not implemented, not selectable). A future local model would be non-external, so the privacy gateway would allow it free text and user-authored data without code changes elsewhere. |

The endpoint, model and key are never configurable from the UI or request data. An invalid model, a missing key or `AI_EXTERNAL_ENABLED=false` make the provider **unavailable** (shown in the UI); the app still starts and works.

## GroqCloud (hosted open-weight models, added 6 Dec 2026)

Groq exposes an OpenAI-compatible API, so the pinned `openai` 3.63.0 SDK is reused (no new dependency). Facts below come from Groq's documentation, read on 6 Dec 2026 (`/docs/openai`, `/docs/structured-outputs`, `/docs/models`, `/docs/reasoning`, `/docs/your-data`, `/docs/errors`, `/docs/rate-limits`). Re-check them before the demonstration.

| Model | Groq status | Strict structured output | Fixed request options (`extra_body`) | Listed price per 1M tokens (input / output) |
|---|---|---|---|---|
| `qwen/qwen3.8-27b` (alternative; only when `AI_GROQ_MODEL` names it) | **Preview**: "may be discontinued at short notice" | listed under "Models with Strict Mode" | `reasoning_effort: "none"`, `reasoning_format: "hidden"` | $0.80 / $4.00 |
| `openai/gpt-oss-120b` (**default**, chosen for the presentation on 6 Dec 2026) | Production | listed under "Models with Strict Mode"; the strict/best-effort comparison table also lists strict support as "Limited (GPT-OSS 20B, 120B)" | `reasoning_effort: "low"`, `include_reasoning: false` (`reasoning_format` is not supported for GPT-OSS) | $0.33 / $0.71 |

- **Strict mode only.** Every request uses `response_format: json_schema` with `strict: true`. There is **no fallback** to best-effort (`strict: false`) or JSON-object mode. If a model rejects strict mode, the request fails safely (`provider_error`). Groq's structured-outputs page is internally inconsistent: one table limits strict mode to GPT-OSS, while the model list includes `qwen/qwen3.8-27b`. Both statements cover GPT-OSS 120B, which is one reason it is the default. Strict support for Qwen is unconfirmed; it is used only when configured explicitly.
- The AURA schemas already meet Groq's strict-mode rules (every object `additionalProperties: false`, every property required; tested). Length and count limits are stripped from the provider copy and **always re-enforced by `schemas.validate`**, together with citation checks.
- **No tools.** Groq's built-in tools (browser search, code interpreter on GPT-OSS) are enabled only through the `tools` parameter. AURA never sends `tools`, `tool_choice`, `functions` or `stream` (tested).
- **No reasoning text in the answer.** With the options above, reasoning text is either not produced (Qwen) or omitted from the response (GPT-OSS). Any non-JSON content, including `<think>` text, is rejected as `invalid_output`. It is never stripped and accepted.
- **No retries.** With retries enabled, the SDK would hold a request thread for up to the server's `retry-after` (up to 2 minutes) on HTTP 429. With `max_retries=0`, a 429 fails at once. It is shown as **"rate-limiting"** (`provider_rate_limited`, HTTP 503), charged at the full reservation, and counted by the circuit breaker. Other errors (400 incl. schema failures, 401, 404, 498 capacity, 5xx, timeout, connection) give `provider_error`. Only the exception class name is audited, never the SDK message.
- **No ambient SDK settings.** The SDK reads `OPENAI_ORG_ID`, `OPENAI_PROJECT_ID`, `OPENAI_CUSTOM_HEADERS` and `OPENAI_ADMIN_KEY` from the environment, and would send the first three as request headers. The Groq provider is **unavailable** while any of them is set, and the built client is re-checked. `OPENAI_BASE_URL` is ignored because `base_url` is passed explicitly.
- **Data handling (Groq's statements, not verified by us):** by default Groq does not retain inference inputs or outputs, apart from usage metadata. Data may be kept for up to 30 days for reliability or abuse investigation. **Zero Data Retention** can be enabled in the console under Data Controls; enable it for the demonstration account. Data is stored in the United States.
- **Rate limits** apply per Groq organization. The docs list 30 requests/min and 1,000 requests/day for both models on the base plan; check your account's actual limits in the console. AURA's own limits (10/min, 50/day per doctor, daily request and budget caps) apply as well.
- **GPT-OSS parameters (re-checked 6 Dec 2026).** `reasoning_effort` accepts only `low`, `medium` or `high` for GPT-OSS; values outside a model's set are rejected with HTTP 400. AURA sends `low`. `reasoning_format` is not supported for GPT-OSS and is never sent for it. `include_reasoning: false` keeps reasoning text out of the response. No other optional parameter is sent (`n`, `logprobs`, `store`, `metadata`, `service_tier`, `seed` and the penalties are left at Groq's defaults or are unsupported).
- **Output tokens.** Groq's chat-completions documentation does not say whether GPT-OSS reasoning tokens count against `max_completion_tokens`. AURA assumes they do: the cap (`AI_MAX_OUTPUT_TOKENS`, 2000) bounds reasoning plus answer. If the cap is reached, `finish_reason` is `length` and the request fails safely (`provider_error`); the cap is not raised automatically. The live smoke test records actual reasoning and completion tokens.
- **Free-tier limits** listed for `openai/gpt-oss-120b`: 30 requests/min, 1,000/day, 8,000 tokens/min, 200,000 tokens/day. One AURA request is about 1,000 to 1,500 prompt tokens plus up to 2,000 output tokens, so several requests in the same minute can reach the token limit and return 429 (shown as "rate-limiting"). During the presentation, leave about 20 to 30 seconds between AI actions.
- Neither model is clinically validated. The UI names the hosted provider and model and says that it is not a local model.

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

The cap uses *estimated* cost, so it is an application safeguard and **not a guaranteed billing limit**. Provider-side budget alerts are notifications, not hard limits. The default `AI_PRICE_PER_1M_TOKENS_USD` of 15.00 is above both Groq models' listed output prices, so Groq reservations are conservative. The only guaranteed control is having no key present, which is enforced for the assessment configuration (startup refuses a key, `AI_PROVIDER≠fake` or external inference).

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

No paid calls were made during development or testing. The OpenAI and Groq adapters are tested against a recording fake of the SDK client, not the live API.

## Enabling GroqCloud for the demonstration (separate installation, fictional data)

Do this on a **separate demonstration installation**: its own key, checkpoint, database and upload directories, never the assessment machine or the assessment checkout. Keys are set in the PowerShell session only. Never put them in `.env`, in a file in the repository, in chat or in a screenshot.

1. In the Groq console: create a dedicated API key for the demonstration and set a low spending limit if one is available. Enable **Zero Data Retention** (Data Controls). Check that `openai/gpt-oss-120b` is still listed on the models page. For the presentation, use a **Free** plan organization with no payment method, so usage cannot be billed.
2. One-time setup of the demonstration installation (PowerShell, from the repository root):
   ```powershell
   $demo = "$env:LOCALAPPDATA\AURA-demo"
   $env:AURA_ENV            = "development"
   $env:AURA_KEY_DIR        = "$demo\keys"
   $env:AURA_CHECKPOINT_DIR = "$demo\checkpoints"
   $env:AURA_DB_PATH        = "$demo\aura.db"
   $env:AURA_UPLOAD_DIR     = "$demo\uploads"
   $env:AURA_MAIL_OUTBOX_DIR = "$demo\mail_outbox"
   .\.venv\Scripts\python.exe -m app.cli init-keys
   .\.venv\Scripts\python.exe -m app.cli init-db
   ```
   Start the server once with the FakeProvider (step 3 without the AI lines), register and confirm a doctor, then seed the curated dataset: `.\.venv\Scripts\python.exe -m app.cli seed-demo --username <doctor>`.
3. Each demonstration session, in a **new** PowerShell window:
   ```powershell
   $demo = "$env:LOCALAPPDATA\AURA-demo"
   $env:AURA_ENV            = "development"
   $env:AURA_KEY_DIR        = "$demo\keys"
   $env:AURA_CHECKPOINT_DIR = "$demo\checkpoints"
   $env:AURA_DB_PATH        = "$demo\aura.db"
   $env:AURA_UPLOAD_DIR     = "$demo\uploads"
   $env:AURA_MAIL_OUTBOX_DIR = "$demo\mail_outbox"
   Remove-Item Env:OPENAI_API_KEY, Env:OPENAI_ORG_ID, Env:OPENAI_PROJECT_ID, Env:OPENAI_CUSTOM_HEADERS, Env:OPENAI_ADMIN_KEY, Env:OPENAI_BASE_URL -ErrorAction SilentlyContinue
   $env:AI_PROVIDER         = "groq"
   $env:AI_EXTERNAL_ENABLED = "true"
   $env:AI_GROQ_MODEL       = "openai/gpt-oss-120b"   # alternative (preview, unverified strict mode): qwen/qwen3.8-27b
   $env:AI_DAILY_BUDGET_USD = "1.00"     # internal accounting at the pessimistic 15.00/1M: about 30 requests/day
   $env:AI_DAILY_REQUEST_CAP = "40"
   $env:GROQ_API_KEY = (Read-Host "Groq API key" -AsSecureString | ForEach-Object { [System.Net.NetworkCredential]::new('', $_).Password })
   .\.venv\Scripts\python.exe run.py
   ```
   `Read-Host -AsSecureString` keeps the key off the screen and out of PowerShell history. The key exists only in that window's process environment. `run.py` also loads `.env`, without overriding variables already set; make sure no `.env` file sets `OPENAI_*` variables or keys.
4. **Fallback to the offline provider** (no network, no key), in the same window after stopping the server:
   ```powershell
   Remove-Item Env:GROQ_API_KEY
   $env:AI_PROVIDER = "fake"; $env:AI_EXTERNAL_ENABLED = "false"
   .\.venv\Scripts\python.exe run.py
   ```
5. Afterwards: close the window and revoke the demonstration key in the Groq console.

### Controlled live smoke test (needs explicit approval: it sends live requests)

The scripted check is `%LOCALAPPDATA%\AURA-demo\smoke\groq_smoke.py`. It lives outside the repository and is not part of the application. It builds a **throw-away installation** in a new `run-<timestamp>` folder and seeds the curated dataset. It then drives the real routes with the Flask test client in six steps: briefing, curated question, draft, approval, refusal of a user-created and an edited curated patient, and FakeProvider fallback with sockets blocked. It sends 3 Groq requests (hard ceiling 6), 65 s apart, and stops at the first HTTP failure without retrying. Every outbound request is observed at the SDK transport and recorded as **metadata only**: destination, header names, parameter names, strict flag, content-check booleans, status, latency, rate-limit headers and token usage. It writes `smoke_report.json`; prompts, outputs and the key are never written. It asks you to confirm a Free-plan organization before sending anything.

Manual check in the browser, on the presentation installation:

1. Open a **seeded** patient, then *AURA Intelligence*. Check that the status card shows "External provider: GroqCloud (hosted, external) · model openai/gpt-oss-120b", the hosted / not-local / not-clinically-validated notice, and the eligibility pill "Curated demonstration patient".
2. **Generate briefing.** Expect cited items and the "AI-generated and unverified … via GroqCloud" banner. A `provider_error` here means Groq rejected the request or cut the output short. Check the AI_REQUEST event in Sentinel, which shows the error class only, and use the offline fallback. An `invalid_output` means the model returned non-conforming content, which was discarded.
3. **Ask** "What allergies are documented?"; check that the answer cites sources that open the right entries.
4. **Generate draft** (progress note); check that nothing is added to the record before approval. Then approve it and check the `ai-assisted` note.
5. Open a **user-created** patient: expect "Not eligible", and no request is sent.
6. Check the request count in Sentinel or the Groq console usage page. Then run the fallback (step 4 above) and confirm that the demonstration banner says "not AI".
