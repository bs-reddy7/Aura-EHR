AURA EHR — Shared Claude Code Instructions

1. Project context
AURA is a locally hosted, security-first, AI-assisted Electronic Health Record (EHR) application for a university Health Informatics project. It is an educational prototype, not a production medical device. Use fictional patient data only.
Presentation: December 7, 2026. Final submission: December 18, 2026. Proposed frontend handoff: December 5, 2026.
The project lead (@bs-reddy7) owns architecture, backend, database, authentication, authorization, security, clinical record integrity, AI pipelines and final integration. Other contributors own their assigned frontend, usability or documentation work.
Read `AGENTS.md` before making changes. It is authoritative for security and engineering rules. Read relevant files in `docs/`, particularly `PRD.md`, `DESIGN.md`, `ARCHITECTURE.md`, `SECURITY.md`, `DATABASE.md`, `AI.md`, `TESTING.md` and `TASKS.md`. If instructions conflict, stop the affected work and report the conflict to the lead; never weaken a security control to resolve it. Do not silently overwrite specifications.

2. Current baseline (December 3, 2026)
Shared Milestone 1: Flask application shell, public pages, authentication interface previews, development-only clinical dashboard, Intelligence and Sentinel previews, responsive navigation, light/dark/system themes, baseline CSP, CSRF, local assets and key initialization.
Approved M1 commit: `083581b`; initial shared merge commit: `4a5a01a`.
Milestone 2: registration, email confirmation, login/logout, password reset, server-side sessions, SQLite, signed authentication rows, audit chain and checkpoints are implemented on the lead's local working tree, pending security hardening and review. Reported 330 passing tests and 93% coverage apply to that local M2 implementation, not the shared M1 baseline.
Remaining: patient CRUD and ownership enforcement, clinical record versioning and integrity, secure medical image upload/display, Sentinel backend, optional AI integration, timeline/charts, frontend integration, SUS evaluation and report.
Inspect the current branch and `docs/TASKS.md` for newer verified progress. Do not assume planned functionality is implemented. Do not claim security or usability results that were not measured.

3. Determine your assignment automatically
Before editing, run:
```sh
git branch --show-current
git status --short
```
Use the branch to determine the permitted assignment. If on `main`, detached HEAD or an unknown branch, do not edit; report the correct branch needed. A contributor's explicit assignment must match the current branch. Branch names are workflow boundaries, not technical access controls.
Branch	Assignment
`backend/development`	Project lead: backend, database, authentication, security, clinical integrity, AI, integration
`ui/landing-page`	Public website, homepage, About EHR, About AURA, branding
`ui/authentication`	Login, registration, recovery and account interface design
`ui/clinical-workspace`	Physician dashboard, patient directory, profiles, clinical forms, timeline and charts
`ui/intelligence-sentinel`	AI assistant and draft review UI, security dashboard and audit UI
`qa/usability`	Accessibility, responsive testing, SUS evaluation, usability findings
`docs/project-report`	Academic report, user manual, presentation and contribution records
Only the project lead may authorize integration work or changes outside these assignments. Never infer authorization merely from access to the repository.

4. Approved technology and product design
Python 3.12, Flask, SQLite, SQLAlchemy, Jinja2, HTML5, CSS3, Tabler (Bootstrap 5), vanilla JavaScript, Chart.js, Flatpickr, Tabler Icons, Inter, Waitress, pytest, Argon2id and a provider-independent AI interface.
Use existing pinned, locally hosted assets. Tabler already includes Bootstrap. Do not introduce React, Next.js, Tailwind, external CDNs, tracking, telemetry or extra dependencies without approval.
Aim for a premium, minimalist healthcare SaaS product, not an unmodified admin template. Take visual inspiration from Linear and Shadcn UI; do not copy their implementation stack. Preserve the existing neutral zinc surfaces, emerald accents, Inter typography, restrained borders, consistent spacing and responsive sidebar. Maintain light, dark and system themes. Improve hierarchy, contrast, keyboard navigation, focus states, form usability, and loading, empty, error and success states. Use purposeful motion only; respect reduced-motion preferences.

5. Frontend assignments and deliverables
ui/landing-page
Improve the hero, especially unused desktop space. Add a clearly labelled fictional product preview, concise physician-focused messaging, subsystem explanations and a polished footer.
Improve Home, About EHR and About AURA. Preserve public route references and navigation.
Do not claim clinical or security capabilities are operational before verified implementation.
ui/authentication
Improve sign-in, registration, recovery and account UI: contrast, compact layouts, password guidance, accessible labels and error feedback.
Preserve the 15-character password policy and all existing fields and integration hooks.
M2 changes authentication templates substantially. On M1, create isolated draft templates or mockups without replacing functional forms. Integrate with approved M2 only after coordination with the lead.
ui/clinical-workspace
Design the dashboard, searchable patient directory, profile header, clinical history tabs, clinical form layouts, timeline and vital-trend components.
Support text inputs, checkbox, radio, native date input, JavaScript date picker, textarea and image input in the relevant designs.
Use clearly labelled fictional previews; do not implement database access or new endpoints. Keep draft components isolated from operational templates until their backend contracts exist.
ui/intelligence-sentinel
Design a contextual patient AI sidebar, briefing cards, source citations, editable documentation draft review, and approval/rejection states.
Design integrity results, verification timestamps, audit tables and version-history views. Show unavailable/unknown states honestly.
Never invent successful verification, AI output or working security actions. Do not implement model providers or security services.
qa/usability
Prepare realistic physician workflow scenarios, accessibility and responsive checklists, standard 10-item SUS questionnaire and scoring instructions.
Record actual findings and reproducible issues. Do not fabricate participant responses, screenshots or scores. Keep participant information private. Do not modify security tests without approval.
docs/project-report
Prepare EHR background, objectives, architecture, report structure, user manual, screenshots, SUS results section, individual contribution tracking and presentation outline.
Respect the 20-page report limit and 10-minute presentation plus 5-minute Q&A. Distinguish implemented features from plans. Do not fabricate results or contribution claims.

6. Frontend file boundaries and integration
Frontend work may modify assigned presentation templates, page-specific CSS, presentation-only JavaScript and local visual assets. Inspect actual paths before editing. Prefer new scoped CSS/JS and reusable components rather than changing `app/static/css/aura.css` or shared layouts; coordinate shared edits with the lead.
Frontend contributors must not change Python routes/services, database models, security configuration, AI provider logic, dependency manifests, runtime configuration, tests that enforce security, or other contributors' assigned files. QA and report contributors should keep work in their assigned documentation/test-report areas unless the lead approves otherwise.
Preserve Jinja variables, field names, form action/method, CSRF fields, validation errors, element IDs and JS hooks. If the interface contract is unclear, inspect the existing templates and ask the lead before changing it. Never invent backend routes or data contracts. Do not add a preview endpoint yourself; use existing development previews or isolated non-operational drafts.
Do not use inline scripts, inline event handlers, inline style attributes, unsafe `|safe` or `innerHTML` for untrusted content, external network assets, or sensitive browser storage. Never weaken CSP or CSRF to make a component work. The current `img-src data:` exception is for embedded image assets, not scripts. Never turn disabled preview actions into fake working controls. Do not expose development previews in assessment mode.

7. Backend and security instructions (lead branch only)
Follow the approved specifications in `AGENTS.md` and `docs/`. Implement only the currently approved milestone. Current immediate priority: M2 hardening, then mandatory patient CRUD with ownership and integrity, then images/Sentinel, then optional AI.
Enforce deny-by-default authorization and server-side doctor ownership for every protected resource and nested object.
Use Argon2id, revocable server-side sessions, atomic expiring single-use tokens, CSRF, field allowlists and parameterized queries.
Authenticate security-relevant session fields; verify authentication state before accepting requests. Address concurrency, rate-limiter bounds, token logging and checkpoint failure before M2 approval.
Reuse the approved HMAC record/version and audit/checkpoint infrastructure; protect ownership metadata, detect replay and missing records, and quarantine unverifiable data. Keep keys outside Git and the database. Never silently regenerate keys.
Document the rollback boundary, including restoration of both DB and checkpoints; independently retained digests are needed to detect that case. Do not claim protection against unrestricted host/key access.
AI is optional, external inference off by default, curated synthetic data only for external providers. No arbitrary tools, SQL, shell, files, unauthorized data, autonomous writes, diagnosis or treatment. Validate output and citations, enforce cost/time limits and require physician approval for documentation. No paid credentials during adversarial assessment.
Use fixture-first tests for critical security boundaries. Never skip failing tests or weaken assertions. Report actual results and residual risks.

8. Local setup for team members
Accept the private GitHub invitation first. Install Git, Python 3.12 and VS Code.
```sh
git clone https://github.com/bs-reddy7/Aura-EHR.git
cd Aura-EHR
git switch <your-assigned-branch>
git branch --show-current
```
Windows PowerShell:
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m app.cli init-keys
$env:AURA_ENV="development"
.\.venv\Scripts\python.exe run.py
```
Run `init-keys` only for a new installation. Never overwrite existing keys. If your approved branch later includes M2, follow its README for `init-db` before startup; M1 does not require that command. If the setup fails, inspect the README and report the error; do not bypass security checks. Open http://127.0.0.1:5000. Keep the terminal running. Use separate local runtime directories if working across installations on the same machine. Never share keys, databases or API credentials.
For tests on Windows:
```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
```
On macOS/Linux use `python3 -m venv .venv`, `.venv/bin/python` instead of the Windows executable, and `AURA_ENV=development .venv/bin/python run.py`. Check README for platform-specific limitations.

9. Development and Git workflow
Verify branch, inspect working tree and relevant specifications. Preserve other people's uncommitted changes.
Present a short plan and intended files; implement only the agreed assignment.
Test relevant workflows, light/dark modes, responsive layouts (375, 768 and 1280 px), keyboard navigation, browser console and CSP. Run the existing regression suite where applicable.
Report changed files, before/after screenshots for UI changes, actual test results, limitations and integration needs.
Review `git status` and `git diff`. Stage only intended files; inspect the staged diff. Never stage secrets, runtime databases, patient data, keys, checkpoints, outbox, logs or virtual environments.
With the contributor's approval, commit and push only their assigned branch. Open a pull request targeting `main` for lead review. For unfinished backend-dependent designs, mark the PR as draft until integration is ready.
```sh
git status
git diff
git add <specific-files>
git diff --cached
git commit -m "UI: improve assigned interface"
git push origin <your-assigned-branch>
```
Never force-push, reset, discard, stash or overwrite others' work without authorization. Never switch branches automatically with a dirty working tree. Never merge your own or another member's PR into main. Only the project lead authorizes merges and can explicitly authorize owner pushes to main. The lead should run regression tests after integration. Do not assume branch protection is enforced on the private repository; these rules apply regardless.
10. Completion report and immediate instruction
At the end of each task, report: branch; changed files; completed work; actual tests/browser checks; screenshots where relevant; limitations; integration dependencies; proposed commit. Stop at the assigned boundary. Do not deploy externally.
When first opened, identify the current branch, summarize its assignment, inspect the existing UI and propose a short plan. Do not automatically start another milestone or make unrelated changes.
