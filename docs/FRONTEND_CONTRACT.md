# Frontend integration contract — M3–M6

All routes below require a valid doctor session. Patient identifiers are random public UUIDs, not authorization credentials. Other doctors' and nonexistent patients return 404. Clinical data must remain escaped by Jinja; scripts and styles must conform to the existing CSP.

| Endpoint | Methods / path | Variables and input |
|---|---|---|
| `clinical.patients` | GET `/patients` | `patients` (verified public_id, full_name and date_of_birth), `search`, `page`, `has_next`; query `q` (max 100 chars), `page` (1-based, 25 rows). |
| `clinical.patient_create` | GET, POST `/patients/new` | `form`, `is_edit=False`; fields `full_name`, `date_of_birth` (ISO date), `csrf_token`. POST redirects to detail; invalid input returns 400 with form errors. |
| `clinical.patient_detail` | GET `/patients/<patient_id>` | `patient` (verified copy: `public_id`, `full_name`, `date_of_birth`, `provenance`, `current_version_no`), `sections` (list of `(spec, entries)` in fixed order vital, medication, allergy, problem, encounter, note), `withheld` (int; > 0 means entries were withheld by integrity verification and the page must not look complete). Deleted patients return 404. |
| `clinical.patient_edit` | GET, POST `/patients/<patient_id>/edit` | `form`, `is_edit=True`; fields as create plus `expected_version_no`; a stale version returns 409. |
| `clinical.patient_delete_confirmation` | GET `/patients/<patient_id>/delete` | `patient`; confirmation only. |
| `clinical.patient_delete` | POST `/patients/<patient_id>/delete` | `csrf_token`, `expected_version_no`; creates a tombstone and redirects to directory. Stale versions return 409. |
| `clinical.patient_history` | GET `/patients/<patient_id>/history` | `history` (verified versions, newest first, with `version_no`, `created_at`, `action` and `data`); available to the owning doctor after deletion. |

### Clinical entries

`<entry_type>` in create URLs is the slug: `vitals`, `medications`, `allergies`, `conditions`, `encounters`, `notes` (unknown → 404). Entry IDs are UUIDs; an entry is only reachable under its own non-deleted patient (otherwise 404, audited).

| Endpoint | Methods / path | Variables and input |
|---|---|---|
| `clinical.entry_create` | GET, POST `/patients/<patient_id>/entries/<entry_type>/new` | `form`, `spec`, `patient`, `entry=None`, `general_errors` (list of strings), `today` (ISO), `radio_fields`. POST redirects to `entry_detail`; invalid input → 400 with field errors. |
| `clinical.entry_detail` | GET `/patients/<patient_id>/entries/<entry_id>` | `patient`, `entry` |
| `clinical.entry_edit` | GET, POST `/patients/<patient_id>/entries/<entry_id>/edit` | as create plus `entry`; hidden `expected_version_no`; stale → 409. |
| `clinical.entry_delete_confirmation` | GET `/patients/<patient_id>/entries/<entry_id>/delete` | `patient`, `entry` |
| `clinical.entry_delete` | POST same path | `csrf_token`, `expected_version_no`; signed tombstone, redirect to patient; stale → 409, non-integer → 400. |
| `clinical.entry_history` | GET `/patients/<patient_id>/entries/<entry_id>/history` | `patient`, `entry`, `history` (newest first: `version_no`, `created_at`, `action`, `is_deleted`, `title`, `rows`). Also available for deleted entries of a non-deleted patient. |

`entry` (verified copy): `public_id`, `entry_type`, `spec`, `effective_date`, `provenance`, `is_deleted`, `current_version_no`, `fields` (raw typed values by field name), `display` (display strings by field name), `title`, `rows` (list of `(label, text)`; text may contain `
`, render with the `multiline` macro in `clinical/_entry_macros.html`). `spec` (registry `EntryType`): `key`, `slug`, `label`, `singular`, `date_label`, `date_widget` (`native`/`flatpickr`), `fields` (each with `name`, `label`, `kind` text/textarea/int/decimal/choice/bool, `required`, `max_len`, `min_value`, `max_value`, `choices`, `unit`).

Form fields (names are stable POST keys; all validated server-side in `entry_types.validate_entry`):

| Type | Fields (control) |
|---|---|
| all | `effective_date` (native `type=date`, except encounters: text input with `data-aura-datepicker` = Flatpickr), `csrf_token`, `expected_version_no` (edit only) |
| vitals | `systolic_bp`, `diastolic_bp`, `heart_rate`, `oxygen_saturation` (number, step 1), `temperature_c`, `weight_kg`, `height_cm` (number, step 0.1) — all optional, at least one required |
| medications | `medication_name`, `dosage`, `frequency` (text), `medication_status` (select) |
| allergies | `substance`, `reaction` (text), `severity` (**radio**, 4 options), `allergy_active` (**checkbox**, value `y`, checked by default on create) |
| conditions | `condition_name` (text), `condition_status` (select), `condition_notes` (textarea) |
| encounters | `encounter_reason` (text), `observations`, `documentation` (**textarea**) |
| notes | `note_title` (text), `note_body` (**textarea**) |

Integration hooks (stable for styling/tests): `data-aura-entry-section="<type>"` and `id="section-<slug>"` on each patient section, `data-aura-entry="<id>"` on rows, `data-aura-integrity-withheld="<n>"` on the integrity alert, `data-aura-entry-form="<type>"` on forms, `data-aura-version="<n>"` on history items. The encounter form loads `vendor/flatpickr-4.6.13` and `js/datepicker.js` via the `vendor_css`, `vendor_js` and `scripts` blocks only on that page.

CSRF tokens are required for every POST. Inputs use explicit server-side allowlists. No inline JavaScript, event handlers or styles are allowed. The global Flask error templates handle 400, 404, 409 and 503; checkpoint failure 503 means the database may have committed and must be verified before retrying.

### Medical images

| Endpoint | Methods / path | Variables and input |
|---|---|---|
| `clinical.image_upload` | GET, POST `/patients/<patient_id>/images/new` | `form` (fields `image` = file input, `caption` ≤ 300 chars, `csrf_token`), `patient`, `max_caption`. Form must use `enctype="multipart/form-data"`. Success → redirect to `image_detail`; rejected file or caption → 400 with `form.image.errors` / `form.caption.errors`; > 6 MB request → 413; rate limit → 429. |
| `clinical.image_detail` | GET `/patients/<patient_id>/images/<image_id>` | `patient`, `image` |
| `clinical.image_file` | GET `/patients/<patient_id>/images/<image_id>/file` | the verified image bytes (use as `<img src>`); 404 if unauthorized, deleted or failing verification |
| `clinical.image_edit` | GET, POST `/patients/<patient_id>/images/<image_id>/edit` | `form` (`caption`, hidden `expected_version_no`), `patient`, `image`, `max_caption`; stale → 409 |
| `clinical.image_delete_confirmation` | GET `/patients/<patient_id>/images/<image_id>/delete` | `patient`, `image` |
| `clinical.image_delete` | POST same path | `csrf_token`, `expected_version_no` → signed tombstone, redirect to patient |
| `clinical.image_history` | GET `/patients/<patient_id>/images/<image_id>/history` | `patient`, `image`, `history` (newest first: `version_no`, `created_at`, `action`, `caption`, `is_deleted`); also for deleted images |

`image` (verified copy): `public_id`, `caption`, `mime_type`, `byte_length`, `width`, `height`, `sha256`, `provenance`, `current_version_no`, `is_deleted`. `clinical.patient_detail` additionally passes `images` (verified, non-deleted). Hooks: `#section-images` / `data-aura-image-section`, `data-aura-image-item="<id>"`, `data-aura-image="<id>"` on the detail `<img>`, `data-aura-image-upload`, `data-aura-image-edit`. Never use the original filename (it is not stored) and never link to files directly.

### AURA Sentinel

| Endpoint | Methods / path | Variables and input |
|---|---|---|
| `sentinel.overview` | GET `/sentinel/` | `report` (`ok`, `verified_at`, `counts[type]` with `verified`/`deleted`/`withheld`/`missing` for `patient`, `clinical_entry`, `patient_image`; `problems` list of `record_type`, `public_id`, `code`, `patient_public_id`; `install_lockdown`; `install_verified_at`), `recent` (up to 10 activity rows), `recent_valid`, `just_verified=False`, `recorded=None` |
| `sentinel.verify` | POST `/sentinel/verify` | `csrf_token`; renders the overview with `just_verified=True` and `recorded` (False under lockdown); rate limit → 429 |
| `sentinel.activity` | GET `/sentinel/activity` | query `category` (`clinical`, `access`, `integrity`, `authentication`), `outcome` (`success`, `denied`, `failure`, `info`), `page`; variables `rows`, `has_next`, `all_valid`, `page`, `category`, `outcome`, `categories`, `outcomes` |

Activity row: `seq`, `ts`, `action`, `label`, `outcome`, `valid`, `actor` ("You"/"System"), `target_type`, `target_public_id`, `patient_public_id`, `details` (only `code`, `channel`, `entry_type`, counts). Invalid rows have no target or details. Hooks: `data-aura-verification-status="verified|failed"`, `data-aura-count="<type>"` with `data-verified/deleted/withheld/missing`, `data-aura-problem="<id>"`, `data-aura-lockdown`, `data-aura-activity`, `data-aura-event="<ACTION>"`, `data-aura-event-valid`. A failed verification must never be styled as success; show "unavailable" rather than zero if a count cannot be computed.

### Timeline, vital trends and dashboard (M6)

| Endpoint | Methods / path | Variables and input |
|---|---|---|
| `clinical.patient_timeline` | GET `/patients/<patient_id>/timeline` | query `type` (repeatable: `registration`, `vital`, `medication`, `allergy`, `problem`, `encounter`, `note`, `image`; none = all), `start`, `end` (ISO dates, optional; invalid values are ignored with a message), `page` (25 per page). Variables: `patient`, `items`, `total`, `has_next`, `page`, `selected`, `kinds` (key → label), `rng` (`start`, `end`, `errors`), `withheld` |
| `clinical.patient_vitals` | GET `/patients/<patient_id>/vitals` | query `start`, `end`. Variables: `patient`, `charts`, `table`, `truncated`, `rng`, `withheld`, `max_points` (200) |
| `clinical.dashboard` | GET `/dashboard` | `dash` (`active_patients`, `clinical_entries`, `images`, `withheld`, `report` (as Sentinel: `ok`, `verified_at`, `counts`, `problems`, `install_lockdown`), `registrations` [{patient, at}], `activity` [{patient, kind, title, at, updated, entry_id, image_id}] (8 newest), `gaps` [{patient, checks[{code, message}]}], `sampled_all`), `active_sessions`, `specialty_label` |

Timeline item: `kind`, `kind_label`, `day` (ordering date), `date_kind` (`clinical` = effective date of the event; `record` = registration or upload time), `title`, `rows` ((label, text) pairs), `recorded_at` (first signed version, UTC), `modified_at` (latest signed version or None), `public_id`. Link targets: registration → `clinical.patient_history`; image → `clinical.image_detail`; other kinds → `clinical.entry_detail`.

Chart object: `key` (`blood_pressure`, `heart_rate`, `temperature`, `weight`, `height`, `oxygen_saturation`), `title`, `unit` (`mmHg`, `bpm`, `°C`, `kg`, `cm`, `%`), `count` (non-null values), and `spec` = `{"labels": ["YYYY-MM-DD", …], "unit": "mmHg", "series": [{"label": "Systolic (mmHg)", "values": [120, null, 130]}]}`. Labels are in chronological order. `null` means not measured on that date and must stay a gap. Render with `<canvas data-aura-chart="chart-<key>">` plus `<script type="application/json" id="chart-<key>">{{ chart.spec | tojson }}</script>`, loading `vendor/chartjs-4.6.2/chart.umd.min.js` and `js/charts.js` via the `vendor_js` and `scripts` blocks. Only render a canvas when `count > 0`. Table row: `date`, `public_id`, `values` (display strings with units, `—` when missing), newest first.

Hooks: `data-aura-timeline-link`, `data-aura-vitals-link` (patient page), `data-aura-timeline` + `data-total`, `data-aura-timeline-item="<kind>"` + `data-day`, `data-aura-timeline-filter`, `data-aura-next-page`, `data-aura-filter-error`, `data-aura-incomplete-history="<n>"`, `data-aura-vital-chart="<key>"` + `data-count`, `data-aura-vitals-filter`, `data-aura-vitals-table`, `data-aura-vitals-row`, `data-aura-stat="patients|entries|images|integrity"` + `data-value`, `data-aura-dashboard-integrity`, `data-aura-dashboard-lockdown`, `data-aura-recent-activity`, `data-aura-activity-item`, `data-aura-recent-patients`, `data-aura-completeness-summary` + `data-count`, `data-aura-gap="<code>"`, `data-aura-active-sessions`.

Rules: never fill missing values with 0, never smooth lines or interpolate, and never add interpretive labels (normal/abnormal, risk). While `withheld > 0`, show the incomplete warning and never a reassuring empty state. The dashboard must not depend on Intelligence, which will be removed from the assessment release.

### AURA Intelligence (presentation release only; removed from the assessment release)

| Endpoint | Methods / path | Variables and input |
|---|---|---|
| `intelligence.workspace` | GET `/patients/<patient_id>/intelligence` | `patient`, `ctx` (`sources`, `withheld`, `excluded_ineligible`, `images_excluded`, `truncated`, `complete`, `checks` [{code, message}], `external`, `patient_eligible`, `patient_reason`), `provider` ({available, reason, name, external, demo, model}), `questions` (key → text), `draft_kinds`, `encounters` (verified encounter sources: `public_id`, `effective_date`, `title`), `drafts`, `drafts_withheld`, `error` (None or {code, message}) |
| `intelligence.briefing` | POST `/patients/<patient_id>/intelligence/briefing` | `csrf_token`. Renders `intelligence/result.html`; refusals re-render the workspace with `error` and status 400/403/429/502/503 |
| `intelligence.ask` | POST `/patients/<patient_id>/intelligence/ask` | `csrf_token`, `question` (one of `allergies`, `medications`, `latest_bp`, `encounters`, `conditions`, `missing_fields`, or `free_text` for non-external providers only), `free_text` (≤ 300) |
| `intelligence.draft_create` | POST `/patients/<patient_id>/intelligence/drafts` | `csrf_token`, `kind` (`encounter_summary` / `progress_note`), `encounter` (encounter public ID for summaries) → redirect to draft |
| `intelligence.draft_detail` | GET `/patients/<patient_id>/intelligence/drafts/<draft_id>` | `patient`, `draft` (`public_id`, `current_version_no`, `status`, `expired`, `title`, `body`, `kind`, `provider`, `model`, `demo`, `sources` [{alias, record_type, public_id, version_no}], `unsupported`, `expires_at`, `approved_entry_public_id`), `errors` |
| `intelligence.draft_edit` | POST `…/drafts/<draft_id>/edit` | `csrf_token`, `expected_version_no`, `title`, `body`; 409 if stale/expired/not pending; 400 on validation errors |
| `intelligence.draft_approve` | POST `…/drafts/<draft_id>/approve` | `csrf_token`, `expected_version_no`, `confirm_review=y` (400 without it); success → redirect to the new note; 409 if stale/expired/not pending or any source version changed |
| `intelligence.draft_reject` | POST `…/drafts/<draft_id>/reject` | `csrf_token`, `expected_version_no` |
| `intelligence.drafts_overview` | GET `/intelligence/` | `drafts` (each also has `patient_name`, `patient_public_id`), `withheld` |

Result page (`intelligence/result.html`): `patient`, `result` (`task`, `status`, `title`, `question`, `provider`, `ctx`, `unsupported`, `items` [{section, heading, text, sources [Source: alias, entry_type, public_id, version_no], unsupported [aliases], no_source}]).

Rules: render all AI text escaped (use the `multiline` macro); always show the provider banner (`data-aura-ai-demo` for FakeProvider, `data-aura-ai-generated` otherwise), the citation disclaimer and the incomplete-record warning. Never hide unsupported-citation markers. Generation buttons are disabled when `provider.available` is false; the free-text option must not be shown when `provider.external`.

Hooks: `data-aura-intelligence-link`, `data-aura-ai-provider` + `data-available`, `data-aura-eligibility`, `data-aura-completeness`, `data-aura-check="<code>"`, `data-aura-ai-form="briefing|qa|draft"`, `data-aura-ai-error="<code>"`, `data-aura-ai-result`, `data-aura-ai-status`, `data-aura-ai-item="<section>"`, `data-aura-ai-empty`, `data-aura-source="<alias>"`, `data-aura-unsupported`, `data-aura-citation-note`, `data-aura-ai-incomplete`, `data-aura-ai-drafts`, `data-aura-draft`, `data-aura-draft-status`, `data-aura-draft-source`, `data-aura-draft-edit|approve|reject`, `data-aura-approved-note`, `data-aura-ai-assisted` (entry detail). Sentinel adds an `ai_draft` count row and an `intelligence` activity category.

Loading state: generation is a normal form POST (no JavaScript). The page waits for the response; FakeProvider responds immediately, and external calls take up to 20 s.

Patient sharing is out of scope. The templates are functional minimal pages using the existing design system; visual polish may change markup but must keep the field names, endpoints, variables and `data-aura-*` hooks above, keep autoescaping, and must never show an empty state as "none recorded" while `withheld` is non-zero.

### Interface hooks added in the clinical UI pass (December 2026)

`data-aura-patient-directory` (directory card), `data-aura-patient-row` (each patient row), `data-aura-patient-form` (create/edit form), `data-aura-delete-confirm="patient|entry|image"` (confirmation pages). Templates may set `crumbs = [(label, href or None), …]` to fill the top-bar breadcrumb trail (`layouts/workspace.html`). `intelligence_available` is a global template variable (true only when the `intelligence` blueprint is registered); every Intelligence link in the workspace and on the public site is conditional on it. Patient-level pages (record, timeline, vital trends, Intelligence) share `clinical/_patient.html::patient_header(patient, active)`, which keeps the `data-aura-timeline-link`, `data-aura-vitals-link` and `data-aura-intelligence-link` hooks.
