# CLAUDE.md — AURA EHR

## Project identity

**Project:** AURA — Intelligent Electronic Health Record System

**Type:** University Health Informatics project.

**Objective:** Build a secure, interactive, physician-first EHR application with AI-assisted clinical workflows and cryptographic record integrity.

**Presentation:** December 7, 2026.

**Final submission:** December 18, 2026.

The application will undergo authorized adversarial security testing by other university teams.

## 1. Operating instructions

Act as a senior software engineer, security engineer and UI/UX developer.

The project lead retains authority over architectural decisions, feature scope, security policies and product design.

- Do not silently change architectural decisions.
- Challenge technically incorrect or insecure requirements.
- Explain important technical trade-offs.
- Do not expand the scope without approval.
- Implement only the currently approved milestone.
- Do not perform destructive operations without approval.
- Never claim that untested functionality is working.
- Never claim the application is unhackable.

## 2. Source of truth

Read the following project files before implementing relevant functionality:

- `AGENTS.md` — Authoritative development and security rules.
- `docs/PRD.md` — Product requirements.
- `docs/ARCHITECTURE.md` — System architecture.
- `docs/SECURITY.md` — Threat model and security requirements.
- `docs/DATABASE.md` — Database schema and integrity rules.
- `docs/DESIGN.md` — UI/UX specifications.
- `docs/AI.md` — AI architecture and permissions.
- `docs/TESTING.md` — Testing requirements.
- `docs/TASKS.md` — Current implementation status.

If documents are missing, empty or contradictory, report the issue. Do not invent requirements or silently resolve architectural conflicts.

## 3. Approved technology stack

- Python 3.12
- Flask
- SQLite
- SQLAlchemy
- Jinja2
- HTML5 and CSS3
- Bootstrap 5 through Tabler
- Vanilla JavaScript
- Chart.js
- Flatpickr
- Waitress
- Argon2id
- pytest
- OpenAI API through a provider-independent interface

Do not introduce Next.js, React, Tailwind, Clerk, Supabase, Sentry or additional infrastructure without approval.

Use version-pinned dependencies and locally hosted frontend assets.

## 4. Product subsystems

### AURA Clinical

Responsible for doctor authentication, patient management, electronic health records, medical images, consultations, clinical timelines and health trends.

### AURA Intelligence

Responsible for authorized patient summaries, patient-specific information retrieval and physician-reviewed documentation drafts.

### AURA Sentinel

Responsible for security event visibility, audit history, record integrity verification and detection of unauthorized modifications.

## 5. Non-negotiable security requirements

- Deny-by-default authorization.
- Every protected resource requires server-side authorization.
- Doctors can access only their own patients.
- Verify clinical record integrity before disclosure.
- Centralize patient ownership validation.
- Centralize clinical record mutations.
- Use parameterized database queries.
- Enforce CSRF protection on every state-changing HTTP method.
- Use Argon2id password hashing.
- Minimum password length of 15 characters.
- Use revocable server-side sessions.
- Use expiring, single-use authentication tokens.
- Validate all inputs on the server.
- Enforce explicit field allowlists.
- Treat uploaded files as untrusted.
- Store medical images outside publicly accessible directories.
- Never expose credentials, tokens, private keys or sensitive data in logs.
- Never weaken security controls merely to make functionality or tests work.

## 6. Record integrity

The approved integrity architecture includes:

- HMAC-SHA256 authenticated clinical records.
- Four independent keys for sessions, records, audit events and checkpoints.
- Keys stored outside the database and repository.
- Deterministic canonical serialization.
- Signed doctor ownership and patient associations.
- Append-only clinical record versions.
- Signed tombstones for deletion.
- HMAC-authenticated audit chains.
- Independently retained integrity checkpoints.
- Reconciliation against authenticated audit history.
- Authenticated medical image manifests.
- Transactional clinical mutations and audit insertion.
- Explicit checkpoint crash-recovery handling.
- Quarantine of records whose authenticity or ownership cannot be established.

Never silently regenerate missing keys.

Do not claim that HMAC signatures alone prevent replay, deletion or rollback.

Document the actual threat boundary, including authentication-state tampering, simultaneous database/checkpoint rollback and unrestricted host access.

## 7. AI restrictions

AI is an optional subsystem. The core EHR must remain functional without it.

The architecture supports:

- OpenAIProvider.
- FakeProvider for deterministic testing.
- Future local LLM providers.

External inference is disabled by default.

Only verified, curated synthetic demonstration data may be transmitted to an external AI provider.

The AI must never:

- Access the database directly.
- Execute SQL or shell commands.
- Access arbitrary files.
- Read application credentials.
- Retrieve unauthorized patient information.
- Autonomously modify medical records.
- Change permissions.
- Make autonomous diagnostic or treatment decisions.

All generated output is untrusted.

Clinical documentation requires explicit physician review and approval.

Validate output schemas, source references, ownership and source versions.

Enforce timeouts, context limits, rate limits and concurrency-safe spending controls.

Never expose paid API credentials during the cybersecurity assessment.

## 8. Design philosophy

AURA must look like a modern healthcare product rather than a generic university dashboard.

UI foundation:

https://github.com/tabler/tabler

Visual inspiration:

https://github.com/Kiranism/next-shadcn-dashboard-starter

Use Shadcn and Linear as design inspiration only.

Design principles:

- Premium minimalist aesthetic.
- Neutral zinc surfaces.
- Restrained emerald accents.
- Locally hosted Inter typography.
- Thin borders and subtle shadows.
- Consistent spacing.
- Responsive layouts.
- Collapsible sidebar.
- Light, dark and system themes.
- Accessible keyboard navigation.
- Clear loading, empty, success and error states.
- Minimal, purposeful animation.

Do not introduce unnecessary visual complexity.

Never display fabricated clinical statistics, security results or AI responses as operational data.

## 9. Development workflow

Follow milestone-driven development.

Before implementation:

1. Read the relevant specifications.
2. Inspect existing code.
3. Confirm the approved scope.
4. Identify security and architectural risks.

During implementation:

1. Create small, modular components.
2. Write tests for critical security boundaries.
3. Preserve existing functionality.
4. Avoid duplicated logic.
5. Keep dependencies minimal.

After implementation:

1. Execute relevant tests.
2. Report actual results.
3. Update affected documentation.
4. Update `docs/TASKS.md`.
5. Report remaining risks and limitations.
6. Stop at the approved milestone boundary.

Never skip failing tests, weaken assertions or remove security checks to obtain a passing result.

## 10. Repository safety

Never commit:

- `.env` files.
- API keys.
- Cryptographic keys.
- Session tokens.
- Runtime databases.
- Uploaded patient files.
- Private email outbox contents.
- Sensitive logs.
- Real patient information.
- Virtual environments.

Use synthetic patient data exclusively.

Do not deploy the application externally.

Do not modify unrelated projects or files outside the AURA workspace and explicitly approved runtime directories.

## 11. Definition of done

A feature is complete only when:

- Its approved requirements are implemented.
- Its authorization boundaries are enforced.
- Relevant functional tests pass.
- Relevant security tests pass.
- Error states are handled.
- The interface is usable.
- Documentation reflects actual behaviour.
- Remaining limitations are disclosed.

A working interface alone does not constitute a completed feature.

## 12. Current milestone

Milestone 1 — Project Foundation and Application Shell.

The approved scope includes:

- Permanent project documentation.
- Flask application factory.
- Secure baseline configuration.
- Dependency management.
- Tabler frontend integration.
- AURA design system.
- Public website pages.
- Authentication interface previews.
- Development-only clinical workspace preview.
- Responsive navigation and themes.
- CSP compatibility testing.
- Application smoke tests.

Do not proceed to full authentication, clinical CRUD, record integrity implementation, AI integration or Sentinel backend functionality until separately approved.