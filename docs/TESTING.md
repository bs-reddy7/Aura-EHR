# Testing

## Running

```powershell
.\.venv\Scripts\python.exe -m pytest -q                 # all tests
.\.venv\Scripts\python.exe -m pytest -q --cov=app       # with coverage
.\.venv\Scripts\python.exe -m pip_audit -r requirements.txt   # dependency audit
```

Tests never read `.env`, never use real keys and never contact the network. Each test gets a temporary key directory created **explicitly** by the fixture through the same function the `init-keys` CLI uses.

## Principles

- Security boundaries are written test-first or fixture-first.
- A failing security test is never skipped, weakened or deleted to get a green run.
- **Capability restriction ≠ model behaviour.** Tests prove application-enforced restrictions (no tools, scoped context, no auto-write, escaped output). They do **not** prove the model resists prompt injection. That is covered by a separate red-team checklist with qualitative results.

## Milestone 1 suite (implemented)

| File | Covers |
|---|---|
| `test_config_keys.py` | refuses to start with missing, malformed or duplicate keys; `init-keys` refuses over existing keys, DB or checkpoint; unknown `AURA_ENV` rejected; assessment is the default; dev preview cannot be enabled in assessment |
| `test_public_pages.py` | public pages and auth interfaces return 200, have navigation and a single `h1`; 404 page is generic |
| `test_security_headers.py` | exact CSP and the full header set on pages, errors and static files |
| `test_csrf_and_access.py` | POST/PUT/PATCH/DELETE without, with a forged or with another session's token → 400; valid token → accepted; non-allowlisted endpoints denied by default; `url_map` sweep in all three configs |
| `test_dev_preview.py` | preview available only in development; absent in assessment and testing |
| `test_static_hygiene.py` | no `\|safe`/`Markup`/inline scripts, handlers or `style=` in templates; no external URLs loaded; vendored file hashes match `MANIFEST.json` |
| `test_repo_hygiene.py` | `git check-ignore` covers `.env`, DBs, keys, uploads, outbox, checkpoints |

## Planned security suite (later milestones)

Authorization sweep over `url_map` (anonymous + cross-doctor, all methods) · ownership tampering · mass assignment · record tampering · **complete record deletion** · **replay of old versions** · **audit truncation** · **checkpoint rollback** (including the documented limit for whole-set rollback without an external digest) · checkpoint crash recovery and torn tail · key handling · **concurrent token consumption** (threads + barrier on a file DB) · **session revocation** and expiry · auth-state tampering · CSRF sweep · **image tampering** and upload failure · **stale and double AI draft approval** · **AI provider failure** (timeout, 5xx, invalid JSON, oversize, bad citations, budget exhausted, concurrent budget reservation) · AI eligibility (spy provider) · output escaping.

## Manual / browser verification (each milestone)

Start the app, visit every page in light and dark mode at mobile and desktop widths, and confirm there are no console errors, no CSP violations (CSP spike page shows 0) and no external requests (network panel).
