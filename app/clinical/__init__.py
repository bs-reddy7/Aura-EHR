"""AURA Clinical: dashboard, patients and typed clinical entries.

Every patient-scoped resource is resolved through app.services.access (owner-scoped SQL
plus integrity verification) and every write goes through app.services.records."""

from __future__ import annotations

from datetime import date

from flask import Blueprint, Response, abort, g, redirect, render_template, request, url_for
from flask_wtf import FlaskForm
from flask_wtf.file import FileField
from wtforms import BooleanField, HiddenField, RadioField, SelectField, StringField, TextAreaField
from wtforms.fields.choices import SelectChoice
from wtforms.validators import DataRequired, Length

from ..auth.forms import SPECIALTY_LABELS
from ..services import accounts
from ..security.ratelimit import RateLimited, limiter
from ..services import access, clinical_views, dashboard as dashboard_service, images, records
from ..services.entry_types import BY_SLUG, TYPES, EntryValidationError
from ..services.transactions import audited_write, report_integrity_failure

bp = Blueprint("clinical", __name__)


class PatientForm(FlaskForm):
    full_name = StringField('Full name', validators=[DataRequired(), Length(min=2, max=120)])
    date_of_birth = StringField('Date of birth', validators=[DataRequired(), Length(min=10, max=10)])
    expected_version_no = HiddenField()


def _not_found(patient_id):
    with audited_write() as tx:
        tx.audit(action='PATIENT_ACCESS_DENIED', outcome='denied', actor_public_id=g.user.public_id,
                 target_type='patient', target_public_id=records.safe_public_id(patient_id))
    abort(404)


@bp.get('/patients')
def patients():
    search = request.args.get('q', '')[:100]
    page = max(request.args.get('page', 1, type=int) or 1, 1)
    patients, has_next = access.list_patients(g.user.public_id, search, page)
    return render_template('clinical/patients.html', patients=patients, search=search, page=page, has_next=has_next)


@bp.route('/patients/new', methods=['GET', 'POST'])
def patient_create():
    form = PatientForm()
    if form.validate_on_submit():
        try:
            public_id = records.create_patient(g.user.public_id, full_name=form.full_name.data,
                                               date_of_birth=form.date_of_birth.data)
        except ValueError as exc:
            form.date_of_birth.errors = [str(exc)]
        else:
            return redirect(url_for('clinical.patient_detail', patient_id=public_id))
    return render_template('clinical/patient_form.html', form=form, is_edit=False), (400 if request.method == 'POST' else 200)


@bp.get('/patients/<patient_id>')
def patient_detail(patient_id):
    record = access.patient_record(g.user.public_id, patient_id)
    if record is None:
        _not_found(patient_id)
    return render_template('clinical/patient_detail.html', patient=record.patient,
                           sections=record.sections, images=record.images, withheld=record.withheld)


@bp.route('/patients/<patient_id>/edit', methods=['GET', 'POST'])
def patient_edit(patient_id):
    patient = access.owned_patient(g.user.public_id, patient_id)
    if patient is None:
        _not_found(patient_id)
    form = PatientForm(obj=patient)
    if request.method == 'GET':
        form.expected_version_no.data = str(patient.current_version_no)
    if form.validate_on_submit():
        try:
            expected = int(form.expected_version_no.data)
            changed = records.change_patient(g.user.public_id, patient_id, expected,
                        full_name=form.full_name.data, date_of_birth=form.date_of_birth.data)
        except records.StaleRecord:
            abort(409)
        except records.RecordIntegrityError:
            report_integrity_failure('patient', records.safe_public_id(patient_id) or 'invalid', 'verification_failed', g.user.public_id)
            abort(404)
        except (ValueError, TypeError) as exc:
            form.date_of_birth.errors = [str(exc)]
        else:
            if not changed:
                abort(404)
            return redirect(url_for('clinical.patient_detail', patient_id=patient_id))
    return render_template('clinical/patient_form.html', form=form, is_edit=True), (400 if request.method == 'POST' else 200)


@bp.post('/patients/<patient_id>/delete')
def patient_delete(patient_id):
    try:
        expected = int(request.form.get('expected_version_no', ''))
    except ValueError:
        abort(400)
    try:
        changed = records.change_patient(g.user.public_id, patient_id, expected, delete=True)
    except records.StaleRecord:
        abort(409)
    except records.RecordIntegrityError:
        report_integrity_failure('patient', records.safe_public_id(patient_id) or 'invalid', 'verification_failed', g.user.public_id)
        abort(404)
    if not changed:
        abort(404)
    return redirect(url_for('clinical.patients'))


@bp.get('/patients/<patient_id>/delete')
def patient_delete_confirmation(patient_id):
    patient = access.owned_patient(g.user.public_id, patient_id)
    if patient is None:
        _not_found(patient_id)
    return render_template('clinical/patient_delete.html', patient=patient)


@bp.get('/patients/<patient_id>/history')
def patient_history(patient_id):
    history = access.patient_history(g.user.public_id, patient_id)
    if history is None:
        _not_found(patient_id)
    return render_template('clinical/patient_history.html', history=history)


# --------------------------------------------------------------------------- clinical entries

# Radio buttons are used for allergy severity (academic requirement A10); other choices
# use selects. Server-side validation lives in services/entry_types.validate_entry.
RADIO_FIELDS = frozenset({'severity'})


def _build_entry_form(spec):
    attrs = {'effective_date': StringField(spec.date_label), 'expected_version_no': HiddenField()}
    for field in spec.fields:
        if field.kind == 'bool':
            attrs[field.name] = BooleanField(field.label)
        elif field.kind == 'choice' and field.name in RADIO_FIELDS:
            attrs[field.name] = RadioField(field.label, choices=[SelectChoice(v, t) for v, t in field.choices], validate_choice=False)
        elif field.kind == 'choice':
            attrs[field.name] = SelectField(field.label, choices=[SelectChoice('', 'Select…')] + [SelectChoice(v, t) for v, t in field.choices],
                                           validate_choice=False)
        elif field.kind == 'textarea':
            attrs[field.name] = TextAreaField(field.label)
        else:
            attrs[field.name] = StringField(field.label)
    return type(spec.key.title() + 'EntryForm', (FlaskForm,), attrs)


ENTRY_FORMS = {key: _build_entry_form(spec) for key, spec in TYPES.items()}


def _entry_not_found(patient_id, entry_id):
    with audited_write() as tx:
        tx.audit(action='ENTRY_ACCESS_DENIED', outcome='denied', actor_public_id=g.user.public_id,
                 target_type='clinical_entry', target_public_id=records.safe_public_id(entry_id),
                 patient_public_id=records.safe_public_id(patient_id))
    abort(404)


def _form_values(form, spec) -> dict:
    """Explicit allowlist: only the registry fields of this entry type are read.

    Checkbox values are passed raw: WTForms would coerce any submitted value to True,
    while the service validator accepts only an absent value or the checkbox value."""
    values = {}
    for field in spec.fields:
        if field.kind == 'bool':
            raw = form[field.name].raw_data
            values[field.name] = raw[0] if raw else None
        else:
            values[field.name] = form[field.name].data
    return values


def _apply_errors(form, exc: EntryValidationError):
    general = []
    for name, message in exc.errors.items():
        if name in form and name not in ('csrf_token', 'expected_version_no'):
            form[name].errors = [message]
        else:
            general.append(message)
    return general


def _render_entry_form(form, spec, patient, *, entry=None, general_errors=(), status=200):
    return render_template('clinical/entry_form.html', form=form, spec=spec, patient=patient, entry=entry,
                           general_errors=list(general_errors), today=date.today().isoformat(),
                           radio_fields=RADIO_FIELDS), status


@bp.route('/patients/<patient_id>/entries/<entry_type>/new', methods=['GET', 'POST'])
def entry_create(patient_id, entry_type):
    spec = BY_SLUG.get(entry_type)
    patient = access.owned_patient(g.user.public_id, patient_id)
    if patient is None:
        _not_found(patient_id)
    if spec is None:
        abort(404)
    patient = access._patient_copy(patient)
    form = ENTRY_FORMS[spec.key]()
    if request.method == 'GET' and spec.key == 'allergy':
        form.allergy_active.data = True
    general = []
    if form.validate_on_submit():
        try:
            entry_id = records.create_entry(g.user.public_id, patient_id, spec.key,
                                            effective_date=form.effective_date.data, values=_form_values(form, spec))
        except EntryValidationError as exc:
            general = _apply_errors(form, exc)
        except records.RecordIntegrityError:
            report_integrity_failure('patient', records.safe_public_id(patient_id) or 'invalid',
                                     'verification_failed', g.user.public_id)
            abort(404)
        else:
            if entry_id is None:
                abort(404)
            return redirect(url_for('clinical.entry_detail', patient_id=patient_id, entry_id=entry_id))
    return _render_entry_form(form, spec, patient, general_errors=general,
                              status=400 if request.method == 'POST' else 200)


def _load_entry(patient_id, entry_id, history=False):
    found = access.owned_entry(g.user.public_id, patient_id, entry_id, history=history)
    if found is None:
        if access.owned_patient(g.user.public_id, patient_id) is None:
            _not_found(patient_id)
        _entry_not_found(patient_id, entry_id)
    return found


@bp.get('/patients/<patient_id>/entries/<entry_id>')
def entry_detail(patient_id, entry_id):
    patient, entry = _load_entry(patient_id, entry_id)
    return render_template('clinical/entry_detail.html', patient=patient, entry=entry)


def _entry_change_errors(patient_id, entry_id, call):
    try:
        changed = call()
    except records.StaleRecord:
        abort(409)
    except records.RecordIntegrityError:
        report_integrity_failure('clinical_entry', records.safe_public_id(entry_id) or 'invalid',
                                 'verification_failed', g.user.public_id)
        abort(404)
    if not changed:
        abort(404)


@bp.route('/patients/<patient_id>/entries/<entry_id>/edit', methods=['GET', 'POST'])
def entry_edit(patient_id, entry_id):
    patient, entry = _load_entry(patient_id, entry_id)
    spec = entry.spec
    form = ENTRY_FORMS[spec.key]()
    if request.method == 'GET':
        form.effective_date.data = entry.effective_date
        form.expected_version_no.data = str(entry.current_version_no)
        for name, value in entry.fields.items():
            form[name].data = '' if value is None else (value if isinstance(value, bool) else str(value))
    general = []
    if form.validate_on_submit():
        try:
            expected = int(form.expected_version_no.data)
        except (TypeError, ValueError):
            abort(400)
        try:
            _entry_change_errors(patient_id, entry_id, lambda: records.change_entry(
                g.user.public_id, patient_id, entry_id, expected,
                effective_date=form.effective_date.data, values=_form_values(form, spec)))
        except EntryValidationError as exc:
            general = _apply_errors(form, exc)
        else:
            return redirect(url_for('clinical.entry_detail', patient_id=patient_id, entry_id=entry_id))
    return _render_entry_form(form, spec, patient, entry=entry, general_errors=general,
                              status=400 if request.method == 'POST' else 200)


@bp.get('/patients/<patient_id>/entries/<entry_id>/delete')
def entry_delete_confirmation(patient_id, entry_id):
    patient, entry = _load_entry(patient_id, entry_id)
    return render_template('clinical/entry_delete.html', patient=patient, entry=entry)


@bp.post('/patients/<patient_id>/entries/<entry_id>/delete')
def entry_delete(patient_id, entry_id):
    try:
        expected = int(request.form.get('expected_version_no', ''))
    except ValueError:
        abort(400)
    _entry_change_errors(patient_id, entry_id, lambda: records.change_entry(
        g.user.public_id, patient_id, entry_id, expected, delete=True))
    return redirect(url_for('clinical.patient_detail', patient_id=patient_id))


@bp.get('/patients/<patient_id>/entries/<entry_id>/history')
def entry_history(patient_id, entry_id):
    patient, entry, history = _load_entry(patient_id, entry_id, history=True)
    return render_template('clinical/entry_history.html', patient=patient, entry=entry, history=history)


# --------------------------------------------------------------------------- medical images

class ImageUploadForm(FlaskForm):
    image = FileField('Image file (JPEG or PNG, up to 5 MB)')
    caption = StringField('Caption')


class ImageCaptionForm(FlaskForm):
    caption = StringField('Caption')
    expected_version_no = HiddenField()


def _image_not_found(patient_id, image_id):
    with audited_write() as tx:
        tx.audit(action='IMAGE_ACCESS_DENIED', outcome='denied', actor_public_id=g.user.public_id,
                 target_type='patient_image', target_public_id=records.safe_public_id(image_id),
                 patient_public_id=records.safe_public_id(patient_id))
    abort(404)


def _load_image(patient_id, image_id, **kwargs):
    found = access.owned_image(g.user.public_id, patient_id, image_id, **kwargs)
    if found is None:
        if access.owned_patient(g.user.public_id, patient_id) is None:
            _not_found(patient_id)
        _image_not_found(patient_id, image_id)
    return found


@bp.route('/patients/<patient_id>/images/new', methods=['GET', 'POST'])
def image_upload(patient_id):
    patient = access.owned_patient(g.user.public_id, patient_id)
    if patient is None:
        _not_found(patient_id)
    patient = access._patient_copy(patient)
    form = ImageUploadForm()
    if form.validate_on_submit():
        if not limiter().hit('image_upload_user', g.user.public_id):
            raise RateLimited()
        upload = form.image.data
        # The client filename and Content-Type are ignored; only the bytes are inspected.
        data = upload.stream.read(images.MAX_UPLOAD_BYTES + 1) if upload else b''
        try:
            image_id = records.create_image(g.user.public_id, patient_id, data=data, caption=form.caption.data)
        except images.ImageRejected as exc:
            form.image.errors = [str(exc)]
        except ValueError as exc:
            form.caption.errors = [str(exc)]
        except records.RecordIntegrityError:
            report_integrity_failure('patient', records.safe_public_id(patient_id) or 'invalid',
                                     'verification_failed', g.user.public_id)
            abort(404)
        else:
            if image_id is None:
                abort(404)
            return redirect(url_for('clinical.image_detail', patient_id=patient_id, image_id=image_id))
    return render_template('clinical/image_upload.html', form=form, patient=patient,
                           max_caption=images.MAX_CAPTION), (400 if request.method == 'POST' else 200)


@bp.get('/patients/<patient_id>/images/<image_id>')
def image_detail(patient_id, image_id):
    patient, image, _ = _load_image(patient_id, image_id)
    return render_template('clinical/image_detail.html', patient=patient, image=image)


@bp.get('/patients/<patient_id>/images/<image_id>/file')
def image_file(patient_id, image_id):
    patient, image, data = _load_image(patient_id, image_id, content=True)
    # ``data`` is exactly the byte string whose length and SHA-256 were just verified.
    response = Response(data, mimetype=image.mime_type)
    response.headers['Cache-Control'] = 'no-store, private'
    response.headers['Content-Disposition'] = 'inline; filename="image' + images.MIME_EXT[image.mime_type] + '"'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    return response


def _image_change(patient_id, image_id, call):
    try:
        changed = call()
    except records.StaleRecord:
        abort(409)
    except records.RecordIntegrityError:
        report_integrity_failure('patient_image', records.safe_public_id(image_id) or 'invalid',
                                 'verification_failed', g.user.public_id)
        abort(404)
    if not changed:
        abort(404)


@bp.route('/patients/<patient_id>/images/<image_id>/edit', methods=['GET', 'POST'])
def image_edit(patient_id, image_id):
    patient, image, _ = _load_image(patient_id, image_id)
    form = ImageCaptionForm()
    if request.method == 'GET':
        form.caption.data = image.caption
        form.expected_version_no.data = str(image.current_version_no)
    if form.validate_on_submit():
        try:
            expected = int(form.expected_version_no.data)
        except (TypeError, ValueError):
            abort(400)
        try:
            _image_change(patient_id, image_id, lambda: records.change_image(
                g.user.public_id, patient_id, image_id, expected, caption=form.caption.data))
        except ValueError as exc:
            form.caption.errors = [str(exc)]
        else:
            return redirect(url_for('clinical.image_detail', patient_id=patient_id, image_id=image_id))
    return render_template('clinical/image_edit.html', form=form, patient=patient, image=image,
                           max_caption=images.MAX_CAPTION), (400 if request.method == 'POST' else 200)


@bp.get('/patients/<patient_id>/images/<image_id>/delete')
def image_delete_confirmation(patient_id, image_id):
    patient, image, _ = _load_image(patient_id, image_id)
    return render_template('clinical/image_delete.html', patient=patient, image=image)


@bp.post('/patients/<patient_id>/images/<image_id>/delete')
def image_delete(patient_id, image_id):
    try:
        expected = int(request.form.get('expected_version_no', ''))
    except ValueError:
        abort(400)
    _image_change(patient_id, image_id, lambda: records.change_image(
        g.user.public_id, patient_id, image_id, expected, delete=True))
    return redirect(url_for('clinical.patient_detail', patient_id=patient_id))


@bp.get('/patients/<patient_id>/images/<image_id>/history')
def image_history(patient_id, image_id):
    patient, image, history = _load_image(patient_id, image_id, history=True)
    return render_template('clinical/image_history.html', patient=patient, image=image, history=history)


@bp.get("/dashboard")
def dashboard():
    return render_template(
        "clinical/dashboard.html",
        active_sessions=len(accounts.active_sessions(g.user)),
        specialty_label=SPECIALTY_LABELS.get(g.user.specialty, g.user.specialty),
        dash=dashboard_service.build(g.user.public_id),
    )


# --------------------------------------------------------------------------- longitudinal views (M6)

def _overview_or_404(patient_id):
    overview = access.patient_overview(g.user.public_id, patient_id)
    if overview is None:
        _not_found(patient_id)
    return overview


@bp.get('/patients/<patient_id>/timeline')
def patient_timeline(patient_id):
    overview = _overview_or_404(patient_id)
    selected = [k for k in request.args.getlist('type') if k in clinical_views.TIMELINE_KINDS]
    rng = clinical_views.parse_range(request.args.get('start'), request.args.get('end'))
    page = max(request.args.get('page', 1, type=int) or 1, 1)
    items, total, has_next = clinical_views.timeline(overview, kinds=set(selected) or None, rng=rng, page=page)
    return render_template('clinical/timeline.html', patient=overview.patient, items=items, total=total,
                           has_next=has_next, page=page, selected=selected, kinds=clinical_views.TIMELINE_KINDS,
                           rng=rng, withheld=overview.withheld)


@bp.get('/patients/<patient_id>/vitals')
def patient_vitals(patient_id):
    overview = _overview_or_404(patient_id)
    rng = clinical_views.parse_range(request.args.get('start'), request.args.get('end'))
    charts, table, truncated = clinical_views.vital_trends(overview, rng)
    return render_template('clinical/vitals.html', patient=overview.patient, charts=charts, table=table,
                           truncated=truncated, rng=rng, withheld=overview.withheld,
                           max_points=clinical_views.MAX_TREND_POINTS)
