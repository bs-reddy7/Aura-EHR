# AURA Intelligence — AI architecture (Milestone 5, P1)

The AI is optional. The core EHR must work fully without it.

## Providers

```
routes → drafts → policy (enabled? eligible? budget?) → context builder → AIProvider.generate()
       → schema validation → AIDraft(pending) → physician review → records.py write
```

| Provider | Purpose |
|---|---|
| `FakeProvider` | Deterministic, offline. Default. Used for tests and the security assessment. Its output is labelled *"Demo provider — not AI"* |
| `OpenAIProvider` | External inference. The endpoint is fixed in code (SDK default host, host-checked). The model comes from a code-level allowlist |
| `LocalProvider` | Interface and documentation only. Not implemented and not shown in the UI |

The endpoint, model and key are never configurable from the UI or from request data. The API key is read from the environment only.

## External inference policy

- `AI_EXTERNAL_ENABLED=false` by default. It is always false in the assessment configuration, and **no API key is present on assessment machines**.
- **Curated data only.** `python -m app.cli seed-demo` loads `scripts/demo_dataset/`, whose SHA-256 is pinned in code. The seeded records carry `provenance=curated-demo-v1` and the system author **inside the signed payload**.
- The external context builder includes only records that are verified, owned and of curated provenance with no user-authored versions. User-created patients and any user-entered free text are **never** sent externally. A checkbox attestation is not a control.
- **External Q&A uses a curated question picker.** Free-text questions and physician dictation go only to FakeProvider (or a future local provider). External drafts use curated data plus structured selections.

## Limits

| Limit | Value |
|---|---|
| Timeout | 20 s connect/read, 1 retry, circuit breaker after 3 failures in 5 min |
| Context | ≤ 12,000 characters (most recent N entries per type, truncation disclosed) |
| Output | ≤ 800 tokens, ≤ 8 KB |
| Rate | 10 requests/min/user, 50/day/user |

**Budget.** The app enforces a daily cap through a concurrency-safe **reservation**:
1. `UPDATE ai_budget SET reserved = reserved + :est WHERE day = :d AND spent + reserved + :est <= cap`. It must affect exactly 1 row, otherwise the request is refused.
2. After the response, the reservation is replaced with the actual cost estimate.
3. A failure releases the reservation.

The cap is based on *estimated* token cost, so it is an application safeguard, **not a guaranteed billing limit**. OpenAI project budget alerts are a notification aid and are **not hard spending limits**. The only guaranteed control is not having a key present.

## Output handling

- The provider returns JSON matching a schema (`items[{text, sources[{record, version}]}]`, `status`), validated first-party. Invalid output → an error state with nothing rendered.
- Each cited `(record, version)` must be in the context sent for this request. Otherwise the item is flagged "unsupported citation".
- **Valid citations are necessary but not sufficient.** They show where to look, not that the statement is true. The UI says so.
- All output is rendered as escaped text.

## Drafts and approval

Approval runs in one transaction under the writer lock:
1. Revalidate ownership of the patient and the draft.
2. Check the patient is not quarantined.
3. Mark the draft approved with a conditional `UPDATE … WHERE status='pending' AND expires_at > now`, which must affect exactly 1 row. This prevents double or concurrent approval.
4. Check that every source version is still the current verified version. Otherwise the draft is **stale** → 409.
5. Write a record version authored by the physician, with `ai_assisted`, the draft ID and source versions signed.
6. Write the audit event and checkpoint.

Drafts expire after 24 h. Rejections are audited.

## Two kinds of claims

- **Application-enforced (deterministic, tested):** no tools or function calling; context built server-side from verified and owned records; no SQL, shell, file or network capability; no autonomous writes; escaped output; limits; budget reservation.
- **Model behaviour (probabilistic, not guaranteed):** whether the model ignores injected instructions in record text. This is evaluated with a red-team prompt set before the demo and reported as observations, never as a guarantee.
