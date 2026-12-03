# Frontend integration contract — M3/M4

All routes below require a valid doctor session. Patient identifiers are random public UUIDs, not authorization credentials. Other doctors' and nonexistent patients return 404. Clinical data must remain escaped by Jinja; scripts and styles must conform to the existing CSP.

| Endpoint | Methods / path | Variables and input |
|---|---|---|
| `clinical.patients` | GET `/patients` | `patients` (verified public_id and full_name), `search`, `page`, `has_next`; query `q` (max 100 chars), `page` (1-based, 25 rows). |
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

AI (M5) and patient sharing (out of scope) are not implemented. The templates are functional minimal pages using the existing design system; visual polish may change markup but must keep the field names, endpoints, variables and `data-aura-*` hooks above, keep autoescaping, and must never show an empty state as "none recorded" while `withheld` is non-zero.
