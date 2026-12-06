# Tasks and progress

Presentation **7 Dec 2026**. Final submission **18 Dec 2026**. Update this file after every milestone with **actual** results.

## Milestone plan

| Milestone | Scope | Status |
|---|---|---|
| M1 | Docs, Flask foundation, secure baseline, Tabler + AURA design system, public pages, auth interfaces, dev preview, CSP spike, smoke tests | ✅ Approved, committed `083581b` (3 Dec) |
| M2 | Database foundation, registration, email confirmation (outbox/SMTP), login/logout, server-side sessions, password reset/change, profile, atomic tokens, auth-state integrity, shared audit chain + checkpoints + verification, `init-db`/`verify`/`checkpoint-digest` CLI | ✅ Approved and committed `e27915d` |
| M3 | Clinical models, `access.py`, `records.py`, patient + clinical entry CRUD with required inputs, signed record versions + tombstones, record reconciliation, verify-before-disclose (reusing the M2 audit/checkpoint/verification infrastructure) | ✅ Approved and committed `f3efb74` |
| M4 | Secure image upload + manifest, basic Sentinel view, patient workspace, full P0 security suite | ✅ Approved and committed `dbbc775` |
| M5 (P1) | AI provider layer (Fake/OpenAI), briefing → drafts/approval → curated Q&A, completeness checks | ✅ Approved and committed `fbae8aa` |
| M6 | Clinical timeline, vital trends (Chart.js), verified physician dashboard | ✅ Implemented 3 Dec (uncommitted); awaiting review |
| M5 add-on | GroqCloud hosted provider for the 7 Dec demonstration (no new feature) | ✅ Implemented 6 Dec (uncommitted); awaiting review; live smoke test pending approval |
| M2 add-on | Local demo inbox for confirmation/reset links + outbox line-wrapping fix (development only) | ✅ Implemented 6 Dec (uncommitted); awaiting review |
| P2 | Command palette, version comparison, MFA, refinements | ⏳ |
| — | SUS evaluation (external, 6 Dec) | ⏳ |

## Local demo inbox and outbox link fix (6 Dec 2026, uncommitted; awaiting review)

Scope (project lead, 6 Dec): make confirmation and reset links reliable for the live presentation. No change to tokens, verification, CSRF, sessions or the security architecture; no page redesign.

### Done
- [x] **Root cause:** `EmailMessage.set_content` chose quoted-printable for the body. Links are at least 79 characters long, so they were folded at 76 characters with a soft `=` break, and copying from the raw `.eml` file gave a broken link. Outbox `.eml` files now use 8-bit encoding (the link stays on one line). SMTP delivery keeps the default encoding.
- [x] `services/demo_inbox.py`: in development (`DEMO_INBOX_ENABLED`, outbox backend only), each confirmation or reset email also writes a `.txt` file to `instance/demo_inbox/port-<port>_install-<id8>/`. The file has the purpose, recipient, UTC creation and expiry time, and the full link on its own line. File names are unique (`O_EXCL`). A failed write never breaks delivery.
- [x] The assessment configuration refuses the inbox; testing has it off by default. The folder is git-ignored (`instance/`, plus an explicit `demo_inbox/`) and has no route. Tokens are not logged.
- [x] `python -m app.cli open-link [--purpose confirmation|reset] [--no-browser]` (development only) opens the newest link of the current installation only, and only if the link matches its `AURA_BASE_URL`. It prints the file path, never the token.
- [x] The "Check your email" page shows a development-only hint with the inbox folder. It is identical whether or not an account exists, so enumeration resistance is preserved.
- [x] `run.py` warns if the port in `AURA_BASE_URL` differs from the serving port.
- [x] `instance/demo_inbox` restricted to the current Windows user with `icacls`. It had inherited modify rights for `CodexSandboxUsers` and two unresolved accounts; the README documents the command.
- [x] Browser verification on a throw-away installation on port 5077 (since deleted):
  - registration produced a `.txt` file whose 79-character link was on one line and used port 5077
  - the link opened the confirmation page; the button confirmed the account; sign-in succeeded
  - reusing the link and an invalid token were both rejected ("Link not valid")
  - the full password-reset flow: the old password was rejected, the new one accepted, and the reused reset link rejected
  - the inbox returned 404 over HTTP, including `..` traversal
  - the token did not appear in the server log
- [x] Tests: `tests/test_demo_inbox.py` (18 after the follow-up), plus a hygiene path in `test_repo_hygiene.py`. Expiry was tested with the clock fixture: confirmation after 25 h and reset after 31 min are rejected. A mutation check confirmed that restoring quoted-printable makes the root-cause test fail. Full suite: **744 passed** (726 previous + 17 new + 1 automatic static-hygiene case for the new module). The added repo-hygiene path was run separately afterwards: 188 passed in the hygiene and inbox suites.

- [x] **Follow-up diagnosis (6 Dec, project lead's running installation).** The inbox stayed empty for two independent reasons:
  1. The running server (`run.py`, port 5000, started 18:43) was in **assessment** mode: `AURA_ENV` was not set in its process, the dev preview returned 404, and there was no inbox hint. In assessment the demo inbox is disabled by design. Without `AURA_*` variables the server used the main installation (`instance/aura.db`, keys in `%LOCALAPPDATA%\AURA`).
  2. No confirmation email was generated. The audit chain shows `REGISTRATION_USERNAME_IN_USE` (17:41 and 17:44 UTC) and `REGISTRATION_EMAIL_IN_USE` (17:14 UTC). The username and email pseudonyms match the only existing account (the project lead's). By design (enumeration resistance) these attempts show the same "Check your email" page.
  Also found: `instance/mail_outbox` no longer existed. It is recreated on the next delivery. The read-only `verify` reports one pre-existing object finding (a patient image that fails integrity verification and is refused at use); it is unrelated and was left untouched.
- [x] Fixes:
  - `start-demo.ps1`: development mode, demo inbox, fixed paths, port and base URL, optional `-Groq` with hidden key input, environment restored on exit; it refuses an occupied port and never creates keys or databases.
  - In development, the "email already in use" notice is also written to the inbox. It has no token and explains that no account was created. `open-link` skips it.
  - The check-email hint now says that existing usernames and emails get no confirmation link.
- [x] Verified with the script on the separate presentation installation (`AURA-demo`, port 5077, `-Installation separate`):
  - registering `drverify` / `morgan.verify@example.org` produced `instance/demo_inbox/port-5077_install-7dc25b42/...-confirmation-....txt` with the full 79-character link
  - the link, the button, and sign-in worked (dashboard)
  - re-registering with the same email produced the `email_in_use` notice file
  - the token did not appear in the server output; the inbox files are owner-only
  - with port 5000 occupied, the script refused and named the process
  Not verified on the main installation: stopping the running server there was not permitted to the assistant.
- [x] Second follow-up (6 Dec, 19:40):
  - Once started with `start-demo.ps1` (port 5000, development, inbox `port-5000_install-8f2f7a77`), the server's three further registrations all reused the username of that existing account. That username already exists, so no email or file was produced.
  - Separately, `python -m app.cli open-link` failed in a second terminal because that terminal lacked the server's settings.
  - Changes:
    - In development, the inbox now also gets a "username already taken, no email was sent" note.
    - `.\start-demo.ps1 -OpenLink` runs `open-link` with the same settings from any terminal; the CLI error message now points to it.
  - **Verified on the running main installation (port 5000):**
    - registering `drpresent` / `jordan.present@example.org` wrote the confirmation `.txt` immediately
    - the link, the confirm button, and sign-in reached the dashboard
    - `.\start-demo.ps1 -OpenLink` found that file
  - The new username note needs a server restart to take effect.

### Limitations
- Inbox and outbox are protected only by filesystem permissions. The `icacls` restriction applies only to the existing folder, so re-apply it if `instance/demo_inbox` is deleted and recreated. `instance/mail_outbox` still has the broader inherited permissions (pre-existing).
- The "Expires" time is computed when the email is written, from the configured lifetime; the token's stored expiry is authoritative. Expiry was verified by automated tests, not in the browser.
- `open-link` uses the default browser of the machine running the command.

## AURA Intelligence — GroqCloud hosted provider (6 Dec 2026, uncommitted; awaiting review)

Scope (project lead, 6 Dec): use GroqCloud open-weight models for the 7 Dec demonstration through the existing provider abstraction. No new AI feature, no schema, crypto, authentication, clinical or public-site change, and no new dependency (the pinned `openai` 3.63.0 SDK is reused).

### Done
- [x] `services/ai/openai_compat.py`: the shared OpenAI-compatible Chat Completions adapter, extracted from `OpenAIProvider` (behaviour unchanged, except that an OpenAI 429 is now also reported as rate limited).
- [x] `services/ai/groq_provider.py`:
  - fixed endpoint `https://api.groq.com/openai/v1`, re-checked after the client is built
  - allowlist `openai/gpt-oss-120b` (default since the 6 Dec review) and `qwen/qwen3.8-27b` (explicit alternative only), with fixed per-model reasoning options
  - strict `json_schema` only, with no downgrade to a weaker output mode
  - no tools and no retries
  - unavailable while `OPENAI_ORG_ID`, `OPENAI_PROJECT_ID`, `OPENAI_CUSTOM_HEADERS` or `OPENAI_ADMIN_KEY` is set (the SDK would forward them)
- [x] Config: `AI_PROVIDER` ∈ {fake, openai, groq}; `GROQ_API_KEY` and `AI_GROQ_MODEL` (server environment only). The assessment configuration refuses every external provider and every external AI key (`OPENAI_API_KEY`, `GROQ_API_KEY`).
- [x] Gateway: every external provider uses the same eligibility, minimization, budget and circuit-breaker path (`EXTERNAL_PROVIDERS`). An HTTP 429 gives a distinct `provider_rate_limited` refusal (503), charged conservatively and audited without the SDK message.
- [x] UI: the workspace, result and draft banners name the hosted provider and model ("GroqCloud (hosted, external)"), and state that it is not a local model and not clinically validated. The FakeProvider labels are unchanged.
- [x] Docs: AI.md (GroqCloud section, PowerShell demonstration setup, controlled smoke test, release checklist), SECURITY.md, TESTING.md, ARCHITECTURE.md, README, `.env.example`.
- [x] Tests: **726 passed** after the review follow-up (658 baseline + 66 in `tests/test_ai_groq.py` + 2 automatic `test_static_hygiene.py` cases for the new modules); application coverage **94%** at the earlier 724-test run (not re-measured after the follow-up). All automated tests use a recording fake of the SDK; no network calls. A mutation check confirmed that disabling the ambient-environment guard, the strict flag or the `GROQ_API_KEY` assessment check makes the corresponding tests fail. `git diff --check` clean, `pip check` OK.

- [x] Review follow-up (6 Dec): default model switched to `openai/gpt-oss-120b` (production); Qwen is used only when `AI_GROQ_MODEL` names it. GPT-OSS parameters re-checked against Groq's docs (`reasoning_effort: low` valid; `reasoning_format` unsupported and never sent; `include_reasoning: false`; strict mode listed). Two tests added for the default and the explicit alternative. A separate demonstration installation was created (`%LOCALAPPDATA%\AURA-demo`, keys only readable by the current user). The live smoke script (`%LOCALAPPDATA%\AURA-demo\smoke\groq_smoke.py`, outside the repository) was dry-run offline against a local stub, for both the success and the failure path.

### Not done / limitations
- **Live verification is pending.** The project lead runs the smoke script with their own key (approved: at most 6 requests, Free plan, curated fictional patients only). Strict-mode support for `qwen/qwen3.8-27b` remains unverified (Groq's page is inconsistent); it is not used for the presentation.
- `qwen/qwen3.8-27b` is a Groq **Preview** model and may be withdrawn at short notice.
- With `openai/gpt-oss-120b`, reasoning tokens count towards the 2,000-token output limit. A long draft could end with `finish_reason=length` and be discarded safely.
- Groq's data-retention statements are the provider's, not verified by us; enable Zero Data Retention on the demonstration account.
- After the presentation, Intelligence is still removed entirely from the assessment release (the checklist now includes the Groq files and keys).

## About AURA — real team members (6 Dec 2026, uncommitted; awaiting review)

- [x] `app/public/team.py` (the single place to edit the team) now holds the seven members exactly as supplied: name, role, contribution summary, and the same areas as a list. A new `focus` field gives each photo's crop point.
- [x] Photos are served from `app/static/team/` with `url_for` (versioned `?v=`). Crop uses `object-fit: cover` plus `data-focus-x/y` attributes mapped to `object-position` by CSS rules (no inline styles; CSP unchanged).
- [x] Behaviour kept: monochrome portraits that turn colour when active on desktop (existing). Added: the same on mobile when a card is opened, hovered or focused; a translucent chip behind the vertical names so they stay readable over photos. No other section changed.
- [x] Verified with Playwright on port 5077:
  - desktop 1440 px: all 6 photos load, faces are in frame in the narrow panels, hover, click to expand, arrow-key navigation, dark mode
  - mobile 360 px: monochrome by default, colour on the opened card, all crops checked
  - no console errors or warnings
  - new test `test_team_portraits_exist_are_versioned_and_have_valid_focus`
- Discrepancies with the supplied list:
  - files are `.jpeg`, not `.jpg`
  - Bashar's file is `beshar.jpeg`
  - member 3's photo arrived later as `mehboob.jpeg` (added 6 Dec; crop point (65, 30)); all seven portraits are now shown
  - the name "mehboob zafar azeemi" is shown capitalised
  - `ram.jpeg` is 3024 × 4032 px (1.2 MB); it loads lazily but could be downsized

## UI pass 5 — About EHR and About AURA rebuilt (6 Dec 2026, branch `ui/premium-redesign`, uncommitted; awaiting review)

Scope: the two public About pages only (routes unchanged). No backend, authenticated-application, CSP or dependency change; no WebGL or new library on these pages. Design: `docs/DESIGN.md` → "About pages — art direction (revision 4)".

**Why revision 4.** The first version of this pass used sticky, scroll-scrubbed scenes (chapters 120–175 vh tall, headings and diagrams hidden until a precise scroll position). Reviewed as unacceptable: long, mostly empty screens. Rebuilt with natural-height sections, content visible by default and one-time reveals.

### Done
- [x] About EHR: hero (definition, explanation, section chips) with a paper → structured-record illustration and switch; 01 What is an EHR (paper vs electronic comparison; EHR/EMR/PHR); 02 Why it matters (organisation, continuity, access, clinical workflows); 03 How digital records connect care (network diagram linked to the list on hover; four-step flow); 04 Trust and protection (privacy, access control, integrity, audit trail linked to a ring diagram; CIA, usability, AI risks, standards without a compliance claim); 05 How AURA approaches this (principle → implementation); closing links to the home story and About AURA. All earlier educational content kept.
- [x] About AURA: philosophy hero; what AURA is; layered architecture with layer buttons; Clinical / Sentinel / Intelligence panels with real fictional-data screenshots linking to the home story; Record Integrity Layer as a four-step chain plus properties and the honest boundary; local-first illustration; team; project facts.
- [x] About AURA hero visual replaced (on request): the heart still and heartbeat line became an abstract lotus-like glass sculpture (inline SVG, three depth layers, inner light, filaments, light trails, particles), with float, pointer depth and scroll parallax; a Pause motion control now covers its loops (the previous hero line looped without one). No new assets or libraries. Test added: decorative, no images or heart, pause control present.
- [x] Hero follow-up (reported: sculpture invisible, caption row misplaced): the browser had combined the new page with a cached older `site.css` (HTML is `no-store`, static files are cached for 1 h in the default configuration). Fixed at the source: `app/static_versioning.py` appends a content-hash version (`?v=<10 hex of SHA-256>`) to every `url_for('static')` URL except web fonts (referenced unversioned from `@font-face`), so any changed asset gets a new URL. No change to cache lifetimes, CSP or headers. The hero caption and Pause motion control moved under the actions; the headline scales with viewport height. Tests: the heart-module test now checks path + version format; new `test_static_urls_are_content_versioned`.
- [x] Team: desktop expanding gallery, mobile horizontal swipe cards, no-JS cards with all details; abstract placeholder portraits; data in `app/public/team.py` as seven explicit, commented entries.
- [x] Motion: one-time reveals via `IntersectionObserver` (also triggered for blocks already scrolled past), SVG draw-ins, subtle GSAP parallax on decorative layers only. The scrubbed About-page timeline code and the old cinematic About CSS were removed.
- [x] Intelligence content stays modular (`public/_intelligence.html`: diagram node, layer button, module panel, clause); without the blueprint none of it renders.
- [x] Tests (`tests/test_public_site.py`, 5 About tests rewritten for the new structure, 1 added for the hero sculpture): sections and links, decorative illustrations, JS-only switch, module links, layer buttons, honest boundary, team accessibility, placeholders labelled not invented, AI-free release. Full suite: **658 passed** (adds the sculpture test, the static-versioning test, and hygiene checks covering `_lotus.html` and `static_versioning.py`), coverage **93%**; `git diff --check` clean (only the pre-existing CRLF notices).
- [x] Browser verification (Chromium via Playwright, development config, throwaway installation): both pages swept top to bottom in 70 %-viewport steps at 1440×900 dark and light, 375×812 dark, reduced motion and JavaScript disabled — every frame shows content, every reveal fired (0 blocks left hidden), no console errors, no CSP violations, no non-local requests, no horizontal overflow. Interactions checked: paper/record autoplay and switch, list → network and pillar → ring highlights, architecture layer pin by click and keyboard, module tilt, team hover/click. Home page regression check clean.

### Open items / limitations
- **Team names, roles, contributions and portraits are not in the repository** and were not invented: seven labelled placeholders until the team fills in `app/public/team.py`.
- Not tested in Firefox or Safari, or with a screen reader (structure checked: one `h1`, headings per section, real buttons with `aria-pressed` / `aria-expanded`, decorative illustrations hidden). The paper ⇄ record morph relies on `@property`; browsers without it switch instantly.

## UI pass 4 — final hero refinement: intact heart, new headline, butterfly emergence (6 Dec 2026, branch `ui/premium-redesign`, uncommitted; awaiting review)

Scope: home-page hero only (heart rendering and model, headline, scroll-driven butterflies, their fallbacks). No backend, authenticated-application, CSP or dependency change. No new runtime asset type: the butterflies are drawn in the existing WebGL stage; the fallback stills are four more WebP files of the same kind.

### Root cause of the "broken" heart (measured on the shipped GLB)
- **Body mesh:** 119 disconnected pieces, 1,951 open (hole) edges and 10,564 non-manifold edges: overlapping chamber shells with coincident shared walls, duplicated valve geometry, open box-clipped vessel ends. Drawn as transparent glass with `depthWrite: false` (back faces, then front faces), every internal layer was visible and sorted unpredictably.
- **Coronary mesh:** aggressive decimation broke the thin tubes into 111 pieces (many 1–5-triangle shards).
- **Great vessels:** an axis-aligned clip box kept branching pulmonary vessels and a detached tube.

### Done
- [x] Model (`frontend/heart/build_heart.py`, deterministic): body re-surfaced as **one closed surface** (voxel union at 0.7 mm, filled, smoothed, marching cubes, Taubin smoothing; result: 1 component, 0 open edges, 2 non-manifold edges, 23.7 k triangles); great vessels limited by distance from the chambers (aorta/arch, pulmonary trunk and SVC stumps; pulmonary arteries/veins and IVC omitted); coronaries moved as whole tube sections onto the new surface, fragments and deeply buried segments dropped (25 components, smallest ≥ 160 triangles); valves no longer shipped. GLB 690 KB → 515 KB. Build-time only additions: scipy, scikit-image (documented in `frontend/heart/README.md`).
- [x] Rendering (`frontend/heart/heart-stage.js`): depth pre-pass → single frosted-jade skin (fresnel alpha 0.5–0.96, clearcoat, sheen, soft emerald inner glow following the beat) → coronaries in relief with edge-on fade. Bundle 550 → 562 KB.
- [x] Headline "More than data. / *A human story.*" and lede "A more human approach to managing, protecting and understanding clinical information." (title and top-left annotation follow). The footer statement is unchanged.
- [x] Butterflies: four original, procedurally drawn butterflies in the same WebGL scene (occluded by the heart through the shared depth buffer), one scrubbed `flight` value in the existing GSAP timeline (no extra scroll length, no new pin), staggered emergence from behind the heart with folded wings opening, curved flight paths towards chapter 02 while the heart recedes slightly; wing beats stop with Pause motion; fully reversible.
- [x] Fallbacks: new "story" stills (heart + three butterflies, light/dark, 700/1400 px) for mobile, reduced motion and no JavaScript; without WebGL the story still fades in with the scroll (never at the top). Plain stills re-rendered from the repaired model.
- [x] `tests/test_public_site.py`: the two copy assertions now check the new headline and lede (no other test changed). `vendor/MANIFEST.json` and `bodyparts3d-4.0/LICENSE.txt` (CC BY change notice) updated for the new model. Full suite: **647 passed**, coverage **93%**; `git diff --check` clean.
- [x] Browser verification (Chromium via Playwright, development config, throwaway installation): 1440×900 dark/light through the sequence and back up with the wheel; 375×812 dark/light; reduced motion; JavaScript disabled; WebGL disabled. No console errors, no CSP violations, no non-local requests, no horizontal overflow in any case. Render loop: 0 draws/s when paused (also after scrolling), with the document hidden and with the story off-screen; resumes correctly; pause persists. Scroll frames 10–11.5 ms average, p95 10.4 ms (this machine's GPU). Mobile, reduced motion and no-JS load no WebGL.

### Limitations
- Performance measured on this machine's GPU only; not on an integrated-GPU laptop or with CPU throttling in this pass.
- The re-surfaced heart is smoother and less detailed than the raw anatomy (no visible valves; pulmonary veins omitted); cut vessel ends are flat caps. It remains a decorative illustration, labelled as such.
- Observed during automated testing: after wheel input, Lenis smooth scrolling overrides an immediate programmatic `window.scrollTo` (pre-existing behaviour, not caused by this pass). Verified unaffected: PageDown/Home keyboard scrolling and the chapter-scale links (land exactly on their sections).
- Not tested in Firefox or Safari.

## UI pass 3 — complete authenticated clinical application (4 Dec 2026, branch `ui/premium-redesign`, uncommitted; awaiting review)

Scope: every page a doctor uses after signing in, plus visual consistency of the authentication pages. No schema change, no new runtime dependency, no change to authentication, authorization, CSRF, integrity, sessions, image storage or AI privacy. Landing-page work stopped.

### Done
- [x] Navigation: removed the "Clinical records — M3" placeholder; sidebar primary *New patient*; *Patients* active on all patient-scoped pages; breadcrumbs on every workspace page; Intelligence links shown only when the blueprint is registered (`intelligence_available`, now a global template variable).
- [x] Rebuilt the raw pages: patient directory (search, verified date of birth, view/edit/delete actions, pagination, empty states), patient create/edit form (labels, required markers, inline linked errors, Save/Cancel), patient delete confirmation, patient version history.
- [x] Patient workspace: identity header, *Add record* menu, tabs (Overview, Timeline, Vital trends, Intelligence, Version history), latest vital signs, section index with counts, per-row Edit/Delete, image gallery.
- [x] All six clinical entry forms, entry detail/delete/history, image upload (local preview), detail, caption edit, delete, history, timeline, vital trends, dashboard, Sentinel, Intelligence and account pages restyled consistently (tokens aligned to the AURA palette, all pairs ≥ 4.7:1).
- [x] Authentication and error pages now use the public-site shell (no motion libraries).
- [x] Backend touch points (read-only): `access.list_patients` also returns the already-verified `date_of_birth`; the Intelligence availability flag moved to the global context processor. Four icons (pencil, trash, arrow-left, upload) added to the vendored Tabler Icons 3.55.0 sprite from the same package (manifest updated).
- [x] Tests: new `tests/test_clinical_ui.py` (9 tests). Full suite **647 passed**, coverage **93%**; `git diff --check` clean; `pip check` OK.
- [x] End-to-end browser workflow (Playwright, separate throwaway installation, fictional doctors and patients): register → confirm via outbox → sign in → create patient (incl. validation errors) → view → edit → vitals → medication → allergy (radio + checkbox, incl. validation error) → note (textarea) → encounter (Flatpickr) → image upload and display → edit entry and caption → timeline and trends → delete entry → second doctor gets 404 on the first doctor's patient, entry, image and edit URLs → delete patient. All steps PASS; password recovery by email also verified. Results in `docs/REQUIREMENTS.md`.
- [x] Browser checks at 375/768/1280/1440 px, light and dark: no horizontal overflow, no console errors, no CSP violations; keyboard order, skip link, menu keyboard operation and focus rings verified.

### Limitations
- SUS evaluation not performed (requires participants); no results are claimed.
- Not tested in Firefox/Safari or with a real screen reader.
- The reset-password GET page still shows the form for an already-used link (submission is refused).
- Directory pagination shows "Page N" without a total (the view does not count patients).
- Timestamps are shown in ISO/UTC form as provided by the views (no locale formatting).

## UI pass 2 — "glass heart" creative direction (4 Dec 2026, branch `ui/premium-redesign`, uncommitted; awaiting visual approval)

Scope: home page rebuilt as one continuous scroll story; cinematic footer on all three site pages. Backend feature freeze respected: no change to authentication, authorization, database, clinical services, integrity, sessions, AI privacy or the CSP; the only Python change remains the public blueprint's `intelligence_available` flag (UI pass 1).

### Done
- [x] Anatomical heart from **BodyParts3D 4.0** (DBCLS, **CC BY 4.0**; heart, chambers, valves, coronary arteries, clipped great vessels), processed by `frontend/heart/build_heart.py` into a 690 KB quantised GLB (54 k triangles). Attribution in the footer, `vendor/bodyparts3d-4.0/LICENSE.txt` and the GLB.
- [x] Candidate rejected: NIH 3D entry 3DPX-022787 ("CC0") — its mesh is named `tripo_mesh_…` (generated with the Tripo AI service) and credited to a third-party website, so the public-domain claim could not be verified; its anatomy was also less accurate.
- [x] Three.js **0.187.0** (MIT) tree-shaken and minified with esbuild 0.28.2 into `static/js/heart-stage.js` (550 KB). Frosted-glass shader (fresnel alpha, clearcoat, environment reflections), luminous coronaries, heartbeat pulse, pointer tilt, silver material and lattice shield for Sentinel. Renders on demand; pauses off-screen and in hidden tabs; DPR ≤ 1.5 with adaptive downgrade; falls back to pre-rendered stills when WebGL is missing or slow; loaded at idle time.
- [x] Sticky visual stage with six chapters (Every heartbeat → Every record → Clinical → Sentinel → Intelligence → Begin), one scroll-scrubbed GSAP timeline, real screenshots as glass panels in front of and behind the heart, information pathways, chapter scale (keyboard navigation), masked typography, lighting that follows the heart.
- [x] Static editorial fallback for < 1024 px, reduced motion and no JavaScript (no WebGL download in those cases); still images rendered from the same model.
- [x] Footer redesigned as a closing frame with an oversized fading wordmark (all site pages).
- [x] Tests: `tests/test_public_site.py` updated (decorative images, panel labels, AI-free variant) and extended (model attribution, size budgets, bundle hygiene, licence of `bodyparts3d-4.0`). **637 passed** (607 baseline + 30 public-site), coverage **93%**; front-end suites re-run after the final edits: 215 passed. `git diff --check` clean (the generated bundle is marked `-text -diff` in `.gitattributes`); `npm audit` (build tools): 0 vulnerabilities; `pip check`: OK.
- [x] Browser verification (Chromium via Playwright, assessment configuration, scratch installation): 375/768/1280/1440/1920 px, light and dark, reduced motion, JavaScript disabled, keyboard order, chapter-scale navigation, simulation in cinematic mode, live theme switch with WebGL, pause control. No console errors, no CSP violations, no horizontal overflow, no non-local requests.
- [x] Performance (Chromium, this machine's GPU): FCP 0.60 s, heart interactive 0.9 s, scroll frames 10 ms (p95 10 ms), 28 requests / 2.95 MB (largest: existing Tabler CSS 747 KB). With 4× CPU throttling: FCP 0.56 s, heart 3.7 s (still image meanwhile), scroll frames 18 ms average / 30 ms p95, long tasks up to 0.63 s during module start-up.

### Limitations
- Performance was measured on a discrete GPU and with CPU throttling only; not on an integrated-GPU university laptop. The slow-render fallback is in place but has not been triggered on real hardware.
- Not tested in Firefox or Safari, or with a real screen reader.
- The glass shader is an artistic approximation (no refraction); at large sizes the overlapping internal surfaces read as milky glass.
- Chapter scrolling is long by design (≈ 7.3 viewport heights on desktop); there is no "skip story" link beyond the chapter scale.
- Building the bundle and model needs Node.js / Python tooling in `frontend/heart/` (not needed to run AURA).

## UI pass — premium public-site redesign (4 Dec 2026, branch `ui/premium-redesign`, uncommitted; awaiting visual approval)

Scope: home, About EHR and About AURA only. Backend feature freeze respected: no change to authentication, authorization, database, clinical services, integrity, sessions, AI privacy or the CSP. The authenticated workspace and the auth pages are unchanged (auth pages keep the standard public shell).

### Done
- [x] "Heartbeat" identity (`docs/DESIGN.md`, "Public site"): ivory/obsidian palette with forest, sage and mint; Manrope, Instrument Serif and Inter; ECG line with an emerging heart, travelling light and aura ring (CSS on SVG); pause control; reduced-motion and no-JS variants.
- [x] Home: hero, product reveal (real dashboard screenshot, perspective → flat), sticky platform story (Clinical, Sentinel, Intelligence), browser-only integrity simulation with genuine demo HMACs, editorial clinical section, closing CTA to `/register` and `/login`, university and fictional-data disclaimers.
- [x] About AURA and About EHR rebuilt as editorial pages. About AURA "Project status" corrected (it still said Milestone 1).
- [x] Intelligence copy isolated in `templates/public/_intelligence.html`, rendered only when the `intelligence` blueprint is registered (context processor in `app/public`).
- [x] Product screenshots captured with Playwright from a separate throwaway installation (scratch directory, port 5077) with `seed-demo` fictional patients and a generated synthetic image.
- [x] New vendored assets (pinned, SHA-256 in `MANIFEST.json`, npm integrity matched, `npm audit`: 0 vulnerabilities): GSAP 3.15.1 + ScrollTrigger (GreenSock Standard "No Charge" License), Lenis 1.3.30 (MIT), Manrope 5.3.0 and Instrument Serif 5.3.0 (OFL).
- [x] Tests: **633 passed** (607 + 26: `tests/test_public_site.py`, four new licence cases), coverage **93%**. `git diff --check` clean, `pip check` OK.
- [x] Browser verification (Chromium via Playwright, assessment configuration): 375/768/1280/1440/1920 px, light and dark, reduced motion, JavaScript disabled, keyboard order and focus rings, mobile menu, simulation by keyboard, pause persistence, theme switching. No console errors, no CSP violations, no horizontal overflow, no non-local requests.

### Limitations
- GSAP is not OSI open source; its licence terms can be amended by Webflow (project lead to confirm acceptance).
- Lenis smooths wheel scrolling on fine-pointer devices; touch, keyboard and reduced-motion users get native scrolling.
- Screenshots are static and must be re-captured if the workspace UI changes. They show sample timestamps from 4 Dec 2026.
- Not tested in Firefox or Safari, or with a real screen reader (only accessibility-tree checks).
- The patient directory page (`/patients`) renders unstyled in the current workspace (observed while capturing screenshots; out of scope here).

## Release decision (3 Dec 2026)

After the 7 Dec presentation, a separate security-assessment release removes **AURA Intelligence entirely** (OpenAI adapter, SDK, routes, drafts, configuration, credentials). The deterministic completeness checks (`app/services/quality.py`) remain. The checklist is in `docs/AI.md` ("Release strategy"). Not implemented yet.

## Milestone 6 — actual results (3 Dec 2026)

No schema change (still **6**) and no new dependency.

### Done
- [x] `access.patient_overview()`: a single verified, owner-scoped snapshot per patient (patient chain, every entry chain, image manifests and bytes, signed creation/modification times, withheld and missing counts).
- [x] **Clinical timeline** (`/patients/<id>/timeline`): registration, vitals, medications, allergies, conditions, encounters, notes and images. Newest first by clinical date; registration and images use their record date, labelled "recorded". Created and last-modified record timestamps are shown separately. Type checkboxes, date range, 25 per page, links to the source records. Kept separate from the security audit history. Withheld or missing records produce an "Incomplete history" warning, never a misleading empty state.
- [x] **Vital trends** (`/patients/<id>/vitals`): six Chart.js charts (BP systolic/diastolic, heart rate, temperature, weight, height, SpO₂) with units. Chronological order; null gaps for missing values (never zero); straight segments (smoothing removed from `static/js/charts.js`); date range; at most 200 most recent measurements; per-chart empty states; accessible table. Data passes through a `<script type="application/json">` block (CSP unchanged). No interpretation.
- [x] **Dashboard**: placeholder cards replaced with verified counts (active patients, entries, images), integrity status, Sentinel link, recent clinical activity, recent registrations, completeness gaps, and integrity and lockdown alerts. No Intelligence dependency (tested in a subprocess).
- [x] All-routes sweep extended to 49 anonymous route×method pairs and 34 cross-doctor pairs.
- [x] Tests: **607 passed** (585 + 22 in `test_m6_views.py`), coverage **93%** (`clinical_views`, `dashboard`, `quality` 100%, `access` 98%). `pip-audit`: no known vulnerabilities. `pip check`: OK. `git diff --check`: clean.
- [x] Browser smoke test (headless Chromium, throwaway installation):
  - **Dashboard:** 5 / 27 / 0, integrity verified, 8 activity rows, 4 patients with gaps; links to patient, records and Sentinel work.
  - **Timeline:** 11 items, newest first; filtering to type=vital from 2026-06-01 → 2 items.
  - **Vital trends:** all six charts rendered; tooltip shows "Systolic 139, Diastolic 88"; the legend toggle hides diastolic; temperature and height show single points; the table has 3 rows.
  - **Tampering:** after modifying a vital under the running server, the timeline and charts excluded it with the incomplete warning, and the dashboard showed the integrity alert with entries 26.
  - No console errors.

### Limitations
- The x-axis is categorical (one tick per measurement date, not proportional in time), because no Chart.js date adapter is vendored. This is stated on the page.
- Dashboard activity, registrations and completeness cover the 50 most recently created patients; counts and integrity cover all of them. Each dashboard view runs a full verification of the doctor's records (fine at prototype scale).
- Images and registration have no clinical date, so they are placed on the timeline by their record date (labelled).
- Not done: dark-mode, mobile and keyboard checks of the new pages.

## Milestone 5 — actual results (3 Dec 2026)

Schema version **6** (adds `ai_drafts`, `ai_budget`); fresh installation required. New dependency: **openai 3.63.0** plus its pinned closure (anyio, annotated-types, h11, httpcore2, httpx2, jiter, pydantic, pydantic_core, sniffio, truststore, typing-inspection). `pip-audit`: no known vulnerabilities; `pip check`: OK.

### Done
- [x] Provider interface: FakeProvider (default, deterministic, labelled "not AI"), OpenAIProvider (official SDK, fixed endpoint, model allowlist, strict JSON schema, no tools), LocalProvider placeholder.
- [x] Privacy and security gateway: session, provider from config, parameter validation, rate limits, verified owner-scoped context, external eligibility, minimization, size limits, budget, circuit breaker, timeout, schema and citation validation, audit.
- [x] Pinned curated dataset (`DATASET_SHA256`) and a signed, CLI-only curated marker on every seeded version; browser edits reset provenance and lose eligibility.
- [x] Patient briefing (vertical slice), curated Q&A (6 questions; free text local only), documentation drafts (encounter summary / progress note) with edit, reject, 24 h expiry and approval into a signed `ai-assisted` clinical note through the existing write path.
- [x] Deterministic completeness checks.
- [x] Intelligence workspace per patient, drafts overview, Sentinel draft counts and intelligence activity.
- [x] Tests: **583 passed** (516 pre-existing + 67 new: 54 in `test_m5_intelligence.py` plus sweep cases), coverage **93%** (`services/ai/*` 94-100%). `git diff --check` clean.
- [x] Browser smoke test (FakeProvider, throwaway installation): seed → patient → Intelligence (demo provider status, no gaps for the curated patient) → briefing (9 cited items across 5 sections, demo banner, disclaimer, source link opens the entry) → curated "latest BP" answered with citation → free-text question answered "not in record" → encounter-summary draft (7 sources) → title edit → approval refused without confirmation → approved → AI-assisted note with pill → draft "approved" → Sentinel verified (1 draft) → drafts overview. No console errors except the intended 400.

### Release strategy (project decision, 3 Dec 2026)
- Live OpenAI inference is **temporary**, for the 7 Dec presentation only, with curated fictional records on a separate development installation. External inference stays disabled by default and is refused by the assessment configuration.
- **After the presentation:** create a separate security-assessment release that removes the OpenAI adapter, the SDK and its transitive pins, the external-inference paths, credentials and configuration (checklist in `docs/AI.md`, "Release strategy").
- **Decision pending (project lead):** keep FakeProvider-only Intelligence (option A) or remove Intelligence entirely (option B).
- **Isolation done now:** the adapter moved to `services/ai/openai_provider.py` (lazy import only when configured); completeness checks moved to `services/quality.py`; a regression test proves the default app loads neither the adapter nor the SDK.
- **Tests after this change: 585 passed.**

### Deviations / decisions for review
- **No paid OpenAI call was made.** The adapter is verified against a recording fake of the SDK; live compatibility of the allowlisted models (`gpt-5-mini`, `gpt-5-nano`, `gpt-5`) with Chat Completions strict JSON schema must be confirmed by the operator before a demo.
- **Model allowlist** chosen from current documentation; `gpt-4.1-mini` was avoided because it is scheduled for shutdown in January 2027.
- **Budget in estimated micro-USD** from a configurable conservative price, not real billing.
- **Seeded records keep the doctor as signed author;** curated status is the signed marker, not a separate system identity (AI.md previously described a "system author").
- **Web edits now set provenance to `user`** (patients and entries); previously provenance was unchanged on edit.
- **Generation is a full-page POST** without a JavaScript loading indicator.
- **Timeline and trend charts** (also listed under M5/P1) were not implemented; this milestone prioritized the AI features as instructed.
- Not done: dark-mode, mobile and keyboard checks of the new pages; a red-team prompt-injection evaluation against a real model.

## Milestone 4 — actual results (3 Dec 2026)

Schema version **5** (adds `patient_images`); fresh installation required, no migration. New dependency: **Pillow 13.0.0** (pinned; no transitive dependencies; `pip-audit`: no known vulnerabilities). New setting: `AURA_UPLOAD_DIR`.

### Done
- [x] Medical images: upload to an owned patient, gallery on the patient page, verified display route, metadata page, caption editing (409 on stale), signed tombstone deletion, authenticated history. Random UUID public IDs and random server storage names; patient and owner come only from the verified URL scope.
- [x] Sanitization (`services/images.py`): JPEG/PNG by magic bytes, 5 MB, ≤ 8192 px per side and ≤ 16.7 MP checked from the header before decoding, bomb warnings as errors, single frame, verify + full decode, EXIF orientation applied, all metadata dropped by rebuilding the image from pixels, re-encode, ≤ 12 MB output.
- [x] Private storage under `AURA_UPLOAD_DIR` (refused inside `app/`), staged upload → rename inside the transaction → commit → checkpoint; failure matrix documented in ARCHITECTURE.md; files never deleted by the application; operator `image-orphans [--quarantine]`.
- [x] Signed image manifests in the shared version chain; verified (including SHA-256 of the bytes) before every disclosure or change and at startup / `verify`; missing-record detection generalized to `rt.record_links` (patients, entries, images, with owner).
- [x] AURA Sentinel: live doctor-scoped verification (counts by type: verified, deleted, withheld, missing; problem list by ID and reason only), lockdown status and last installation verification time, manual "Verify my records now" (CSRF, rate-limited, audited `RECORDS_VERIFIED`, never repairs), filterable and paginated MAC-verified activity limited to the doctor's own and actor-less events about their account or authenticated records.
- [x] CLI seeder review: operator context ignored inside any HTTP request (tests cover query, headers, cookies, form fields); every clinical audit event now records `channel` (`web` / `operator-cli`), shown in Sentinel.
- [x] All-routes authorization sweep (M1-M4): every protected endpoint classified; anonymous denial on all 38 route×method pairs; cross-doctor 404 with no data change on all 24 owner-scoped pairs; self-scoped pages leak no other doctor's identifiers.
- [x] Tests: **516 passed** (438 pre-existing + 78 new: `test_m4_images.py` 48, `test_m4_sentinel.py` 15, `test_m4_route_sweep.py` 4, plus parametrized cases), application coverage **93%**. `pip-audit`: no known vulnerabilities. `pip check` OK. `git diff --check` clean.
- [x] Browser smoke test (headless Chromium, Waitress, development config, throwaway installation): register → confirm → seed → login → patient → upload JPEG with EXIF → image renders (480×360) → served with `image/jpeg`, `nosniff`, `no-store, private`, inline generic filename, EXIF maker string absent → gallery → caption edit → 2-version history → Sentinel all verified (5/27+1/1) → manual verification recorded → stored file modified on disk → file route 404, patient page integrity alert with empty gallery, Sentinel "failed" with the image ID → second image deleted (file 404, tombstone in history, both files retained). No console errors apart from the intentional 404.

### Deviations / decisions for review
- **No separate `integrity_incidents` table:** incidents are authenticated `INTEGRITY_FAILURE` audit events, which Sentinel reads. This avoids an unauthenticated side table.
- **"Staged upload" design** was not specified in the docs; the implemented design and its failure matrix are in ARCHITECTURE.md.
- **Image metadata lives only in the signed manifest** (as planned in DATABASE.md); the row holds identity, binding, storage name and tombstone.
- **Full-file hashing on every view** (gallery, detail, file, Sentinel, startup) is simple and safe but adds I/O; acceptable at prototype scale.
- **Images are not re-verified between the gallery check and the browser's later `<img>` request;** the file route re-verifies independently, so a tampered file is never served.
- **Clinical audit events now include `details.channel`** (`web` / `operator-cli`); patient events previously had empty details.
- **Unrestricted host access** (reading `AURA_KEY_DIR`) and simultaneous rollback of database, checkpoints and upload store remain outside the protection boundary.
- Not done: dark-mode, mobile and keyboard checks of the new pages; the sidebar "Clinical records — M3" placeholder is left for the frontend team.

## Milestone 3 — actual results (3 Dec 2026)

Patient slice by Codex (preserved), clinical entries, seeding and the M3 suite completed in this session. Schema version **4** (adds `clinical_entries`); a separate fresh installation is required, no migration.

### Done
- [x] Patient CRUD, search, tombstones, history, 409 on stale edits (Codex slice, unchanged behaviour; its verifier was generalized into the shared `records._verify_chain`).
- [x] `clinical_entries` with typed columns for six types (vital, medication, allergy, problem/"medical condition", encounter, note) and one registry (`services/entry_types.py`) that drives forms, validation, signing and display.
- [x] Create, read, edit, delete (signed tombstone) and authenticated version history for every type; optimistic concurrency (409).
- [x] Integrity: versions bind record ID, entry type, patient, owner, author, version, previous MAC, timestamp, action, deletion state, provenance and validated fields; verified before disclosure and before modification; startup/`verify` reconciliation; read-time detection of wholesale entry deletion via authenticated patient association; withheld entries shown as an explicit "record incomplete" alert.
- [x] Academic form controls (A10): text (medication name etc.), number (vitals), checkbox (allergy active), radio (allergy severity), native date (all types except encounters), Flatpickr (encounter date), textarea (encounter documentation, clinical notes, condition notes). Server-side validation and CSRF on all.
- [x] Functional templates (patient sections, entry form/detail/delete/history, error states); FRONTEND_CONTRACT.md updated.
- [x] `python -m app.cli seed-demo --username U`: 5 fictional patients, 28 entries, 2 revisions, all through the signed write services; refuses re-run and unconfirmed accounts; never deletes.
- [x] Tests: **438 passed** (372 pre-existing + 66 new in `test_m3_clinical_entries.py`), application coverage **92%**.
- [x] Browser smoke test (gstack headless Chromium, Waitress, development config, throwaway installation): register → outbox confirm → login → seed via CLI while the server runs (picked up by re-verification) → patient page with six sections → encounter with Flatpickr (calendar opens, picks today) → markup in text shown escaped → allergy create with radio + checkbox, validation errors shown (400), edit → 2 versions, delete → 404 + 3-version history → raw DB tampering shows the withheld alert and hides the allergy. No console errors apart from the intentional 400/404 responses.

### Deviations / decisions for review
- **Schema bumped 3 → 4** (fail-closed on schema-3 installations; no migration).
- **Withheld entries are reported at patient level**, not per section: once columns may be forged the section is not trustworthy. Empty sections say "No verified …" while anything is withheld.
- **`IntegrityRuntime.entry_parents`** was added to the M2 runtime (built from authenticated audit events, updated after commit) to detect complete entry deletion at read time.
- **Seeder operator context:** writes outside an HTTP request are allowed only inside `records.operator_seed_context()` (CLI), for a verified and confirmed doctor. The audit actor is the doctor; provenance `curated-demo-v1` is in the signed payload.
- **Checkbox raw-value validation:** WTForms coerces any checkbox value to true; the raw value is validated instead (found by a test).
- **Deleted patients:** entries are not individually tombstoned; they become unreachable through the deleted patient.
- Not done (out of M3 scope or deferred): images (M4), Sentinel view (M4), `integrity_incidents` table (incidents are audit events), all-method `url_map` authorization sweep (planned P0 suite, M4), AI eligibility (M5), keyboard/screen-reader and dark-mode visual checks of the new pages.

**Deferral ladder if P0 slips** (apply in order; never cut security controls of shipped features):
1. Drop P2.
2. Drop P1 visualisations and completeness checks.
3. Reduce AI to a briefing only.
4. Drop the interactive timeline.
5. Collapse entry types to vitals, medications, allergies and notes.
6. Design pass reduced to tokens + shell.

## Milestone 2 — actual results (3 Dec 2026)

**M2 hardening:** session MACs cover idle fields; old sessions are rejected rather than re-signed. For this greenfield prototype the compatibility procedure is a separate fresh installation and new accounts, preserving the old files and audit history (README). Limiter capacity is 10,000 buckets, and all login attempts count. A failed post-commit checkpoint enters lockdown and returns an uncertain-outcome 503. See SECURITY.md for navigation and other limits.

Final hardening verification: **348 tests passed**, application coverage **92%**, `pip-audit` reported no known vulnerabilities, and `git diff --check` passed. Browser authentication smoke testing was not repeated in this pass; the previous M2 browser result below predates these changes.

### Done
- [x] Flask-SQLAlchemy + SQLite: foreign keys, WAL, `synchronous=FULL`, busy timeout, explicit `BEGIN`, single-writer lock (thread + OS file lock), single-server lock in `run.py`.
- [x] Explicit initialization (`python -m app.cli init-db`). It refuses existing databases or checkpoints; the app refuses to start without a database and never recreates it. Schema-version and key-fingerprint binding.
- [x] Schema: `installation_meta`, `audit_events` (append-only triggers), `users`, `user_sessions`, `auth_tokens` with unique and foreign-key constraints and CHECKs.
- [x] Authentication-state integrity: HMAC rows (session key, domain-separated), `state_version` and audited `(version, MAC digest)`, an in-memory expected state rebuilt from the verified chain (replay detection), reconciliation (deletion detection), fail-closed handling with `INTEGRITY_FAILURE` audit events, and the rule "never re-sign without verifying".
- [x] Shared audit chain and checkpoints (one per audit event), full startup verification, crash recovery (DB ahead, torn tail), integrity lockdown (503 writes + banner), `verify [--expect]` and `checkpoint-digest` CLI. Designed for reuse by clinical records.
- [x] Registration (field allowlist, email-validator, Argon2id, ≥15 characters, local blocklist, pattern and personal-info checks), duplicate handling, email confirmation (GET page → POST + CSRF, single use, 24 h, supersession, 3/h per account), resend.
- [x] Login (generic errors, constant Argon2 work, 5/min/IP and 20 attempts/h/account), server-side sessions (digest storage, HttpOnly + SameSite=Lax, Secure + `__Host-` with TLS, rotation, 30 min sliding idle, 8 h signed absolute, credential-version binding), logout (POST + CSRF).
- [x] Forgot and reset password (generic response, 30 min single-use tokens, all sessions revoked), password change (current password required, all sessions revoked, caller gets a new session), profile (full name and specialty only), active sessions page with per-session and "other sessions" sign-out, MAC-verified security activity.
- [x] Authenticated workspace shell (`/dashboard`) with the real doctor name, a working account menu and logout. Unimplemented modules are shown as unavailable with milestone tags; there is no preview banner and no sample data.
- [x] Safe redirects (`next` allowlisted to local GET routes, not auth pages); email links from `AURA_BASE_URL` only.
- [x] Tests: **330 passed** (209 pre-existing + 121 new), coverage 93%. `pip-audit`: no known vulnerabilities. `pip check`: OK.
- [x] Browser verification (headless Chromium against Waitress, development config):
  - register: a common password is rejected with both reasons; a valid passphrase succeeds
  - outbox email → confirmation page (database unchanged after GET) → POST confirms → link reuse is rejected
  - wrong password and unknown username produce the identical message
  - a protected page redirects to login, and login returns to it via `next`
  - cookie is HttpOnly + SameSite=Lax
  - dashboard shows the real name with no preview banner; account menu and sessions/activity page work; logout works
  - forgot → reset email → new password set → old password rejected → new password works → logout
  - all 192 requests went to 127.0.0.1, with no JS or CSP errors (only browser log lines for the intentional 400/401 page responses)
  - `verify` afterwards: OK, 21 events = 21 checkpoints

### Deviations / decisions for review
- **Flask-Limiter was not used.** A small in-memory limiter (`security/ratelimit.py`) is used instead: one fewer dependency, per-account keys and isolated tests. It shares Flask-Limiter's restart limitation.
- **`python -m app.cli verify` and `checkpoint-digest` were implemented now** (planned for M3), because the replay and rollback tests require them.
- **Flask `SECRET_KEY` is derived** from the session key (HMAC label `AURA-FLASK-SECRET-v1`) instead of reusing the raw key.
- **Registration enumeration hardening:** duplicate usernames and emails now receive the generic check-email redirect.
- **Tests were written after the core modules in this session**, not strictly before. The critical boundaries (atomic tokens, replay, truncation, rollback, crash recovery) all have dedicated tests now.

## Milestone 1 — actual results (3 Dec 2026)

### Done
- [x] Documentation: AGENTS.md (authoritative), README, PRD, ARCHITECTURE, SECURITY (incl. auth-state tampering, replay vs HMAC, whole-set rollback + external digest), DATABASE, DESIGN, AI (incl. concurrency-safe budget reservation; provider alerts ≠ hard limits), TESTING, TASKS. CLAUDE.md preserved unchanged (already references AGENTS.md).
- [x] App factory with three configs. `AURA_ENV` defaults to **assessment**. Fails closed on an unknown env, dev preview/debug/external AI in assessment, or disabled CSRF.
- [x] Four-key loading from `AURA_KEY_DIR`. Startup refuses missing, malformed or duplicate keys. `python -m app.cli init-keys` refuses over existing keys, a database or checkpoints. No automatic key generation anywhere.
- [x] Baseline security headers + strict CSP on every response. Global CSRF on POST/PUT/PATCH/DELETE. Deny-by-default endpoint guard. Generic error pages. Waitress entry point bound to loopback.
- [x] Pinned `requirements.txt` / `requirements-dev.txt`. `pip-audit`: no known vulnerabilities. `.env.example` without secrets. `.gitignore` extended and test-verified.
- [x] Vendored, pinned assets with licences and a SHA-256 manifest: Tabler 1.8.1, Tabler Icons 3.55.0 (56-icon sprite), Chart.js 4.6.2, Flatpickr 4.6.13, Inter 5.3.0 (latin + latin-ext). npm registry integrity hashes were verified at download.
- [x] AURA design system (`aura.css`): zinc/emerald tokens, light/dark/system themes, Inter, shell, components and states.
- [x] Layouts (base, public, app) and Jinja component macros (icon, page header, button, card, field, select, password with length meter, checkbox, alert, empty state, skeleton, pill, theme switch, dialog, preview banner).
- [x] Public pages: Home, About EHR, About AURA. Auth interfaces: Login, Register, Forgot password (GET-only, submit disabled and labelled).
- [x] Development-only preview (`/dev/preview/*`): Overview, Patients, Clinical records, Appointments, Intelligence, Sentinel, Settings, plus a CSP spike page. Not registered in testing or assessment.
- [x] Tests: **178 passed**, coverage 98% (`app/`).
- [x] Browser verification in headless Chromium against Waitress (development config):
  - 0 console errors on all 14 pages (only the expected 404 on a missing URL)
  - all requests to 127.0.0.1
  - CSP spike: dropdown, tooltip, popover, toast, collapse, modal (focus trap, Escape, focus return), offcanvas, tabs, accordion, Flatpickr (selected 2026-12-01) and Chart.js all work, with **0 unexpected CSP violations**
  - enforcement self-test: inline script and inline style **blocked**
  - themes switch and persist across reloads
  - sidebar collapses to a 64 px rail on desktop and becomes an off-canvas drawer on mobile (Escape and focus return work)
  - no horizontal overflow at 375 / 768 / 1280 px (after a fix)

### Open items / decisions for review
- `img-src 'self' data:`: required by Tabler's CSS (36 `data:` SVG form-control icons). Scripts and styles stay `'self'`. Needs approval (the alternative is maintaining 36 overrides).
- "Appointments" preview section: **not in the approved scope**. It is shown only as a labelled placeholder.
- Test access model (loopback vs LAN) is still undecided.
- Team member names are needed for the About page.
