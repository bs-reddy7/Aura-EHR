# Assignment requirements — verification

Source: *EHR Application of Health Informatics* (ISHProject2627.pdf, Prof. Dr. Mouzhi Ge). The application is built from the physician's perspective.

**How each requirement was verified**

- **Browser (E2E):** a real workflow in Chromium driven by Playwright on 4 December 2026, against a separate throwaway installation (its own keys, database, checkpoints, outbox and uploads in a scratch directory; assessment configuration; port 5077). Two fictional doctors were registered for the run (Dr. Carla Weiss, Dr. Daniel Ost), plus fictional patients and a generated "SYNTHETIC TEST IMAGE". Each step was asserted programmatically (status codes, page content, counts). No console errors other than the intentional 400/404 responses, and no CSP violations, were recorded.
- **Automated:** the pytest regression suite (see `docs/TESTING.md`); the test files named below exercise the same behaviour without a browser.
- **Inspection:** code or configuration review.

Results are **PASS** only when the stated procedure was actually carried out and succeeded.

## Mandatory requirements

| # | Requirement (assignment) | Page | Route(s) | Form / functionality | Verification | Result |
|---|---|---|---|---|---|---|
| M1 | Frontend with HTML5, CSS3 and Bootstrap 5+ | all pages | — | Jinja2 HTML5 templates; Tabler 1.8.1 (Bootstrap 5.3) + `aura.css`/`site.css`; limited JS (vanilla, Chart.js, Flatpickr; GSAP/Lenis/three.js on the public home page only) | Inspection of `app/templates`, `app/static` | PASS |
| M2 | Backend Python + Flask + database | — | — | Flask 3, SQLAlchemy, SQLite | Inspection of `requirements.txt`, `app/` | PASS |
| M3 | Navigation menu with static pages (EHR info, login, registration, about us) | Home, About EHR, About AURA, Sign in, Register | `/`, `/about-ehr`, `/about`, `/login`, `/register` | Site header navigation (collapses to a menu on small screens) and footer | Browser: pages rendered at 375–1920 px, light/dark; `tests/test_public_pages.py` | PASS |
| M4 | Doctor registration | Create your doctor account | `GET/POST /register` | Full name, username, work email, specialty, password, confirmation, synthetic-data checkbox | Browser E2E step 1 (two doctors registered → `/register/check-email`); `tests/test_m2_registration_confirmation.py` | PASS |
| M5 | Registration with email confirmation | Confirm your email | `/confirm-email/<token>` (GET shows, POST confirms) | Single-use, expiring link written to the local outbox | Browser E2E step 2 (link read from the outbox `.eml`, confirmed by POST, redirected to sign-in); automated suite | PASS |
| M6 | Login with username and password check | Sign in | `GET/POST /login` | Username + password (Argon2id) | Browser E2E step 3 (→ `/dashboard`); old password rejected after reset (M8); `tests/test_m2_login_sessions.py` | PASS |
| M7 | Strong password suggestion | Register, Change password, Reset password | `/register`, `/account/password`, `/reset-password/<token>` | Passphrase guidance, live length meter (min. 15), server-side policy (e.g. rejects passwords containing the name) | Browser: guidance and meter visible; a password containing the doctor's name was refused with “Do not include your name, username or email address in your password.”; `tests/test_m2_password_account.py` | PASS |
| M8 | Forgot password with email | Reset your password | `GET/POST /forgot-password`, `GET /reset-password/<token>`, `POST /reset-password` | Email request → single-use 30-minute link in the outbox → new password | Browser: reset link from the outbox used, new password set; old password rejected, new password accepted; reusing the link refused (“This link is not valid”, HTTP 400) | PASS |
| M9 | Doctor can create a patient EHR | New patient | `GET/POST /patients/new` | Full name (text), date of birth (native date); labels, required markers, inline errors, Save/Cancel | Browser E2E step 4a (empty submit → HTTP 400 with two field errors) and step 4 (patient created); `tests/test_clinical_ui.py`, `tests/test_m3_patient_boundary.py` | PASS |
| M10 | Doctor can read patient EHRs (own list) | Patients, patient record | `GET /patients`, `GET /patients/<id>` | Searchable directory (name, date of birth, actions); record with six sections, images, timeline, trends, version history | Browser E2E step 5 (1 directory row, 6 sections) and step 14 | PASS |
| M11 | Doctor can update a patient EHR | Edit patient, clinical entry edit, image caption edit | `GET/POST /patients/<id>/edit`, `/entries/<id>/edit`, `/images/<id>/edit` | Optimistic version check; new signed version | Browser E2E step 6 (2 patient versions), step 13 (allergy edited: severity, checkbox; 2 versions), step 13b (caption) | PASS |
| M12 | Doctor can delete patient EHR data | Delete confirmations | `GET/POST /patients/<id>/delete`, `/entries/<id>/delete`, `/images/<id>/delete` | Confirmation page; signed tombstone; history retained | Browser E2E step 15 (medication deleted → 404) and step 16 (patient deleted → directory empty, record 404) | PASS |
| M13 | Each doctor can only view and change their own patients | — | all patient-scoped routes | Ownership enforced in SQL and in signed records; foreign records → 404 (audited) | Browser E2E step 17 (second doctor: no directory rows; patient, entry, image file and edit URLs → 404/404/404/404); `tests/test_m3_patient_boundary.py`, `tests/test_m4_route_sweep.py` (34 cross-doctor pairs) | PASS |
| M14 | At least 3 input data fields | New medication | `/patients/<id>/entries/medications/new` | `medication_name`, `dosage`, `frequency` (text); also patient name, substance, reaction, note title | Browser E2E step 8; `tests/test_m3_clinical_entries.py::test_required_academic_form_controls` | PASS |
| M15 | At least 1 checkbox | New / edit allergy | `/entries/allergies/new` | `allergy_active` (checkbox shown as a switch) | Browser E2E steps 9 (checked) and 13 (unchecked → “Inactive”) | PASS |
| M16 | At least 1 radio button group | New / edit allergy | `/entries/allergies/new` | `severity` (4 radio options as option cards) | Browser E2E step 9a (missing selection → error next to the group), step 9 (Moderate), step 13 (Severe) | PASS |
| M17 | At least 1 date input | New patient, entry forms, filters | `/patients/new`, `/entries/{vitals,medications,allergies,conditions,notes}/new` | Native `<input type="date">` | Browser E2E steps 4, 7–10 | PASS |
| M18 | A date picker from a JS library | New / edit encounter | `/entries/encounters/new` | Flatpickr 4.6.13 on `effective_date` | Browser E2E step 11 (calendar opened, today's date clicked → `2026-12-04`, encounter saved) | PASS |
| M19 | At least 1 textarea | Clinical note, encounter, condition | `/entries/notes/new`, `/entries/encounters/new` | `note_body`, `documentation`, `observations`, `condition_notes` | Browser E2E step 10 (multi-line note saved and displayed) | PASS |
| M20 | Image upload and display | Upload medical image, image detail, patient gallery | `/patients/<id>/images/new`, `/images/<id>`, `/images/<id>/file` | JPEG/PNG upload with local preview; re-encoded, stored privately, served after authorization and integrity check | Browser E2E step 12 (preview shown; uploaded image displayed at 960 × 720 px) | PASS |
| M21 | SUS usability survey | — | — | To be conducted with real participants by the team | Not part of the application; no results are claimed | NOT TESTED |
| M22 | Report and presentation | — | — | Team deliverables | Outside this repository task | NOT TESTED |

## Optional enhancements (not required by the assignment)

| Enhancement | Where | Verification | Result |
|---|---|---|---|
| Vital signs, medications, allergies, conditions, encounters, notes as typed records | patient record | Browser E2E steps 7–11 | PASS |
| Clinical timeline and vital-sign trend charts | `/patients/<id>/timeline`, `/vitals` | Browser E2E step 14 (8 timeline items, 4 charts, 2 table rows) | PASS |
| Version history for patients, entries and images | `…/history` | Browser E2E steps 6 and 13 | PASS |
| Record integrity (HMAC-signed versions, audit chain, checkpoints) and AURA Sentinel | `/sentinel/` | Automated suites (`tests/test_m2_integrity.py`, `tests/test_m4_sentinel.py`); Sentinel page rendered in the browser | PASS (automated) |
| Physician dashboard with verified counts | `/dashboard` | Browser (rendered with real counts) | PASS |
| AURA Intelligence (presentation release only) | `/patients/<id>/intelligence` | Rendered with the offline demonstration provider; `tests/test_m5_intelligence.py` | PASS (automated) |
| Light and dark themes, responsive layout, keyboard navigation | all pages | Browser at 375/768/1280/1440 px, both themes; skip link and tab order checked | PASS |

## Notes

- The reset-password page (GET) still displays the form for a link that has already been used; the submission is refused. Single use is enforced where the password would change.
- The registration rate limit (in-memory, per IP) returned HTTP 429 after repeated attempts during testing, as designed; the throwaway server was restarted to reset it.
