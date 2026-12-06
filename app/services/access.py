"""Owner-scoped patient and clinical-entry access with integrity verification before
disclosure. Routes never query patient-scoped models directly.

Every nested resource is resolved *through* its owned patient: the SQL filter joins the
patient to the current doctor, the patient chain is verified, and only then is the entry
looked up by ``(patient_id, public_id)`` and verified against its signed patient and owner
bindings. Values handed to templates are plain copies, because reporting an integrity
failure rolls back the session and expires ORM objects.
"""
import json
from types import SimpleNamespace

from sqlalchemy import select

from ..models import ClinicalEntry, Patient, PatientImage, RecordVersion, User, db
from . import clock
from .auth_state import check_user
from .entry_types import TYPES, display_rows, display_value, entry_title
from .records import (ENTRY, IMAGE, RecordIntegrityError, safe_public_id, verify_entry, verify_image,
                      verify_patient, version_history)
from .transactions import refresh_if_changed, report_integrity_failure
from .verification import get_runtime


def owned_patient(owner_public_id: str, patient_public_id: str, *, include_deleted=False, report=True):
    rt = get_runtime()
    if report:
        # A concurrent audited write can otherwise advance rt.expected while this
        # request still has an older SQLite snapshot, falsely flagging replay.
        try:
            with rt.writer.hold():
                db.session.rollback()
                refresh_if_changed(rt)
                return owned_patient(owner_public_id, patient_public_id,
                                     include_deleted=include_deleted, report=False)
        except RecordIntegrityError:
            db.session.rollback()
            report_integrity_failure('patient', safe_public_id(patient_public_id) or 'invalid',
                                     'verification_failed', owner_public_id)
            return None
    owner = db.session.execute(select(User).where(User.public_id == owner_public_id)).scalar_one()
    check_user(rt.keys, rt.expected, owner)
    patient = db.session.execute(select(Patient).join(User, Patient.owner_id == User.id).where(
        User.id == owner.id, Patient.public_id == patient_public_id)).scalar_one_or_none()
    if patient is None:
        return None
    verify_patient(patient, owner, rt.expected, rt.keys)
    if patient.is_deleted and not include_deleted:
        return None
    return patient


def list_patients(owner_public_id: str, search: str = '', page: int = 1):
    owner = db.session.execute(select(User).where(User.public_id == owner_public_id)).scalar_one()
    check_user(get_runtime().keys, get_runtime().expected, owner)
    query = select(Patient.public_id).join(User, Patient.owner_id == User.id).where(
        User.id == owner.id, Patient.is_deleted.is_(False))
    if search:
        query = query.where(Patient.full_name.icontains(search[:100], autoescape=True))
    ids = db.session.execute(query.order_by(Patient.id).offset((max(page, 1) - 1) * 25).limit(26)).scalars().all()
    result = []
    for public_id in ids:
        patient = owned_patient(owner_public_id, public_id)
        if patient is not None:
            # Keep only verified values: reporting a later integrity failure rolls
            # back the session and expires ORM objects already in this list.
            result.append(SimpleNamespace(public_id=patient.public_id, full_name=patient.full_name,
                                          date_of_birth=patient.date_of_birth))
    return result[:25], len(ids) > 25


def patient_history(owner_public_id: str, patient_public_id: str):
    patient = owned_patient(owner_public_id, patient_public_id, include_deleted=True)
    if patient is None:
        return None
    versions = db.session.execute(select(RecordVersion).where(RecordVersion.record_type == 'patient',
        RecordVersion.record_public_id == patient.public_id).order_by(RecordVersion.version_no.desc())).scalars().all()
    return [SimpleNamespace(version_no=v.version_no, created_at=v.created_at,
                            action=json.loads(v.payload)['action'], data=json.loads(v.payload)['data']) for v in versions]


# --------------------------------------------------------------------------- clinical entries

def _patient_copy(patient) -> SimpleNamespace:
    return SimpleNamespace(public_id=patient.public_id, full_name=patient.full_name,
                           date_of_birth=patient.date_of_birth, provenance=patient.provenance,
                           current_version_no=patient.current_version_no, is_deleted=patient.is_deleted)


def _entry_data(entry_type: str, effective_date: str, fields: dict) -> dict:
    return {'effective_date': effective_date, **fields}


def _entry_copy(entry) -> SimpleNamespace:
    spec = TYPES[entry.entry_type]
    fields = {f.name: getattr(entry, f.name) for f in spec.fields}
    data = _entry_data(entry.entry_type, entry.effective_date, fields)
    return SimpleNamespace(public_id=entry.public_id, entry_type=entry.entry_type, spec=spec,
                           effective_date=entry.effective_date, provenance=entry.provenance,
                           is_deleted=entry.is_deleted, current_version_no=entry.current_version_no,
                           fields=fields, display={f.name: display_value(f, fields[f.name]) for f in spec.fields},
                           title=entry_title(entry.entry_type, data),
                           rows=display_rows(entry.entry_type, data))


def _report_all(failures, owner_public_id):
    for target_type, public_id, code in failures:
        report_integrity_failure(target_type, public_id, code, owner_public_id)


def _load_owned(owner_public_id: str, patient_public_id: str):
    """(owner, patient) verified, under the caller's writer hold. Raises RecordIntegrityError."""
    rt = get_runtime()
    owner = db.session.execute(select(User).where(User.public_id == owner_public_id)).scalar_one()
    patient = owned_patient(owner_public_id, patient_public_id, report=False)
    return owner, patient, rt


def patient_record(owner_public_id: str, patient_public_id: str):
    """The verified patient and its verified, non-deleted entries grouped by type.

    Returns None if the patient is not owned, deleted or unauthentic. Entries that fail
    verification, were moved here from elsewhere, or whose authenticated audit state says
    they belong to this patient but are missing, are withheld and counted in ``withheld``.
    """
    rt = get_runtime()
    failures: list = []
    with rt.writer.hold():
        db.session.rollback()
        refresh_if_changed(rt)
        try:
            owner, patient, rt = _load_owned(owner_public_id, patient_public_id)
        except RecordIntegrityError:
            failures.append(('patient', safe_public_id(patient_public_id) or 'invalid', 'verification_failed'))
            patient = None
        if patient is None:
            db.session.rollback()
            _report_all(failures, owner_public_id)
            return None
        rows = db.session.execute(select(ClinicalEntry).where(ClinicalEntry.patient_id == patient.id)
                                  .order_by(ClinicalEntry.effective_date.desc(), ClinicalEntry.id.desc())).scalars().all()
        sections = {key: [] for key in TYPES}
        present = set()
        for entry in rows:
            present.add(entry.public_id)
            try:
                verify_entry(entry, patient, owner, rt.expected, rt.keys)
            except RecordIntegrityError:
                failures.append((ENTRY, entry.public_id, 'verification_failed'))
                continue
            if not entry.is_deleted:
                sections[entry.entry_type].append(_entry_copy(entry))
        gallery = []
        for image in db.session.execute(select(PatientImage).where(PatientImage.patient_id == patient.id)
                                        .order_by(PatientImage.id.desc())).scalars().all():
            present.add(image.public_id)
            try:
                manifest, _ = verify_image(image, patient, owner, rt.expected, rt.keys, content=True)
            except RecordIntegrityError:
                failures.append((IMAGE, image.public_id, 'verification_failed'))
                continue
            if not image.is_deleted:
                gallery.append(_image_copy(image, manifest))
        failures.extend((kind, rid, 'missing_row') for kind, rid in sorted(
            key for key, (parent, _owner) in rt.record_links.items()
            if key[0] in (ENTRY, IMAGE) and parent == patient.public_id and key[1] not in present))
        result = SimpleNamespace(patient=_patient_copy(patient),
                                 sections=[(TYPES[k], sections[k]) for k in TYPES],
                                 images=gallery, withheld=len(failures))
        db.session.rollback()
        _report_all(failures, owner_public_id)
        return result


def owned_entry(owner_public_id: str, patient_public_id: str, entry_public_id: str, *, history=False):
    """``(patient, entry[, history])`` as verified copies, or None (404 for the caller).

    Deleted patients hide all their entries. Deleted entries are only reachable for history.
    """
    rt = get_runtime()
    failures: list = []
    result = None
    with rt.writer.hold():
        db.session.rollback()
        refresh_if_changed(rt)
        try:
            owner, patient, rt = _load_owned(owner_public_id, patient_public_id)
            if patient is not None:
                entry = db.session.execute(select(ClinicalEntry).where(
                    ClinicalEntry.patient_id == patient.id,
                    ClinicalEntry.public_id == entry_public_id)).scalar_one_or_none()
                if entry is not None:
                    try:
                        verify_entry(entry, patient, owner, rt.expected, rt.keys)
                    except RecordIntegrityError:
                        failures.append((ENTRY, entry.public_id, 'verification_failed'))
                    else:
                        if history or not entry.is_deleted:
                            result = (_patient_copy(patient), _entry_copy(entry))
                            if history:
                                result += (_history_copies(entry.entry_type, entry.public_id),)
        except RecordIntegrityError:
            failures.append(('patient', safe_public_id(patient_public_id) or 'invalid', 'verification_failed'))
        db.session.rollback()
        _report_all(failures, owner_public_id)
        return result


def _history_copies(entry_type: str, public_id: str) -> list:
    items = []
    for payload in version_history(ENTRY, public_id):
        snap = payload['data']
        data = _entry_data(entry_type, snap['effective_date'], snap['fields'])
        items.append(SimpleNamespace(version_no=payload['version_no'], created_at=payload['created_at'],
                                     action=payload['action'], is_deleted=snap['is_deleted'],
                                     title=entry_title(entry_type, data), rows=display_rows(entry_type, data)))
    return items


# --------------------------------------------------------------------------- medical images

def _image_copy(image, manifest: dict) -> SimpleNamespace:
    return SimpleNamespace(public_id=image.public_id, is_deleted=image.is_deleted,
                           current_version_no=image.current_version_no, caption=manifest['caption'],
                           mime_type=manifest['mime_type'], byte_length=manifest['byte_length'],
                           width=manifest['width'], height=manifest['height'], sha256=manifest['sha256'],
                           provenance=manifest['provenance'])


def owned_image(owner_public_id: str, patient_public_id: str, image_public_id: str, *,
                history=False, content=False):
    """Verified image access through its owned, non-deleted patient.

    Returns ``(patient, image, extra)`` or None. ``extra`` is the verified history list when
    ``history`` is set, the verified file bytes when ``content`` is set, otherwise None.
    Manifest *and* stored bytes are verified on every call; deleted images are reachable
    only for history, and their bytes are never served.
    """
    rt = get_runtime()
    failures: list = []
    result = None
    with rt.writer.hold():
        db.session.rollback()
        refresh_if_changed(rt)
        try:
            owner, patient, rt = _load_owned(owner_public_id, patient_public_id)
            if patient is not None:
                image = db.session.execute(select(PatientImage).where(
                    PatientImage.patient_id == patient.id,
                    PatientImage.public_id == image_public_id)).scalar_one_or_none()
                if image is not None:
                    try:
                        manifest, data = verify_image(image, patient, owner, rt.expected, rt.keys, content=True)
                    except RecordIntegrityError:
                        failures.append((IMAGE, image.public_id, 'verification_failed'))
                    else:
                        if history or not image.is_deleted:
                            extra = None
                            if history:
                                extra = [SimpleNamespace(version_no=p['version_no'], created_at=p['created_at'],
                                                         action=p['action'], caption=p['data']['caption'],
                                                         is_deleted=p['data']['is_deleted'])
                                         for p in version_history(IMAGE, image.public_id)]
                            elif content:
                                extra = data
                            result = (_patient_copy(patient), _image_copy(image, manifest), extra)
        except RecordIntegrityError:
            failures.append(('patient', safe_public_id(patient_public_id) or 'invalid', 'verification_failed'))
        db.session.rollback()
        _report_all(failures, owner_public_id)
        return result


# --------------------------------------------------------------------------- Sentinel

def _counter() -> dict:
    return {'verified': 0, 'deleted': 0, 'withheld': 0, 'missing': 0}


def verify_doctor_records(owner_public_id: str):
    """Verify every clinical record of one doctor (patients, entries, images incl. bytes).

    Only this doctor's records are touched: patients selected by owner in SQL, children by
    those patients' IDs, and "missing" records from the authenticated audit state filtered
    to this owner / these patients. Nothing is repaired or re-signed. Failures are reported
    as INTEGRITY_FAILURE audit events (once per object per process).

    ``problems`` contains only record type, public ID, reason code and the patient ID; never
    clinical content. ``ok`` is True only if every record verified and nothing is missing.
    """
    rt = get_runtime()
    failures: list = []
    with rt.writer.hold():
        db.session.rollback()
        refresh_if_changed(rt)
        owner = db.session.execute(select(User).where(User.public_id == owner_public_id)).scalar_one()
        check_user(rt.keys, rt.expected, owner)
        from ..models import AIDraft
        try:   # Intelligence is optional and will be removed from the assessment release
            from .ai.drafts import verify_draft
        except ImportError:  # pragma: no cover - only without the Intelligence package
            verify_draft = None
        counts = {'patient': _counter(), ENTRY: _counter(), IMAGE: _counter(), 'ai_draft': _counter()}
        problems = []
        seen = set()
        patients = db.session.execute(select(Patient).where(Patient.owner_id == owner.id)
                                      .order_by(Patient.id)).scalars().all()
        my_patient_ids = {p.public_id for p in patients}
        my_patient_ids |= {key[1] for key, (_parent, own) in rt.record_links.items()
                           if key[0] == 'patient' and own == owner_public_id}

        def fail(kind, rid, code, patient_public_id):
            counts[kind]['withheld'] += 1
            problems.append(SimpleNamespace(record_type=kind, public_id=rid, code=code,
                                            patient_public_id=patient_public_id))
            failures.append((kind, rid, code))

        for patient in patients:
            seen.add(('patient', patient.public_id))
            try:
                verify_patient(patient, owner, rt.expected, rt.keys)
                patient_ok = True
                counts['patient']['deleted' if patient.is_deleted else 'verified'] += 1
            except RecordIntegrityError:
                patient_ok = False
                fail('patient', patient.public_id, 'verification_failed', patient.public_id)
            children = [(ENTRY, e) for e in db.session.execute(
                select(ClinicalEntry).where(ClinicalEntry.patient_id == patient.id)).scalars()]
            children += [(IMAGE, i) for i in db.session.execute(
                select(PatientImage).where(PatientImage.patient_id == patient.id)).scalars()]
            if verify_draft is not None:
                children += [('ai_draft', d) for d in db.session.execute(
                    select(AIDraft).where(AIDraft.patient_id == patient.id)).scalars()]
            for kind, row in children:
                seen.add((kind, row.public_id))
                if not patient_ok:
                    fail(kind, row.public_id, 'parent_unverified', patient.public_id)
                    continue
                try:
                    if kind == ENTRY:
                        verify_entry(row, patient, owner, rt.expected, rt.keys)
                    elif kind == IMAGE:
                        verify_image(row, patient, owner, rt.expected, rt.keys, content=True)
                    else:
                        verify_draft(row, patient, owner, rt.expected, rt.keys)
                except RecordIntegrityError:
                    fail(kind, row.public_id, 'verification_failed', patient.public_id)
                    continue
                counts[kind]['deleted' if getattr(row, 'is_deleted', False) or patient.is_deleted else 'verified'] += 1
        for key, (parent, own) in sorted(rt.record_links.items()):
            mine = own == owner_public_id if key[0] == 'patient' else parent in my_patient_ids
            if mine and key not in seen:
                counts[key[0]]['missing'] += 1
                problems.append(SimpleNamespace(record_type=key[0], public_id=key[1], code='missing_row',
                                                patient_public_id=parent))
                failures.append((key[0], key[1], 'missing_row'))
        verified_at = clock.now_iso()
        record_ids = {k[1] for k in seen} | {p.public_id for p in problems}
        db.session.rollback()
    _report_all(failures, owner_public_id)
    return SimpleNamespace(ok=not problems, verified_at=verified_at, counts=counts, problems=problems,
                           record_ids=record_ids, install_lockdown=bool(rt.lockdown_reason),
                           install_verified_at=rt.verified_at)


# --------------------------------------------------------------------------- longitudinal views (M6)

def patient_overview(owner_public_id: str, patient_public_id: str):
    """One verified snapshot of a patient for timeline, trend and dashboard views.

    Returns None if the patient is not owned, deleted or unauthentic. Otherwise:
    ``patient`` (copy), ``registered_at`` / ``updated_at`` (signed version timestamps),
    ``entries`` and ``images`` (verified, non-deleted copies with ``recorded_at`` = first
    signed version time and ``modified_at`` = latest signed version time, or None), and
    ``withheld`` (records that failed verification or are missing per the authenticated
    audit state). Unverified records contribute nothing but are counted.
    """
    rt = get_runtime()
    failures: list = []
    with rt.writer.hold():
        db.session.rollback()
        refresh_if_changed(rt)
        try:
            owner, patient, rt = _load_owned(owner_public_id, patient_public_id)
            payloads = verify_patient(patient, owner, rt.expected, rt.keys) if patient is not None else None
        except RecordIntegrityError:
            failures.append(('patient', safe_public_id(patient_public_id) or 'invalid', 'verification_failed'))
            patient = None
        if patient is None:
            db.session.rollback()
            _report_all(failures, owner_public_id)
            return None
        result = SimpleNamespace(patient=_patient_copy(patient), registered_at=payloads[0]['created_at'],
                                 updated_at=payloads[-1]['created_at'] if len(payloads) > 1 else None,
                                 entries=[], images=[], withheld=0)
        present = set()
        for entry in db.session.execute(select(ClinicalEntry).where(ClinicalEntry.patient_id == patient.id)
                                        .order_by(ClinicalEntry.id)).scalars():
            present.add(entry.public_id)
            try:
                entry_payloads = verify_entry(entry, patient, owner, rt.expected, rt.keys)
            except RecordIntegrityError:
                failures.append((ENTRY, entry.public_id, 'verification_failed'))
                continue
            if not entry.is_deleted:
                copy = _entry_copy(entry)
                copy.recorded_at = entry_payloads[0]['created_at']
                copy.modified_at = entry_payloads[-1]['created_at'] if len(entry_payloads) > 1 else None
                result.entries.append(copy)
        for image in db.session.execute(select(PatientImage).where(PatientImage.patient_id == patient.id)
                                        .order_by(PatientImage.id)).scalars():
            present.add(image.public_id)
            try:
                manifest, _ = verify_image(image, patient, owner, rt.expected, rt.keys, content=True)
            except RecordIntegrityError:
                failures.append((IMAGE, image.public_id, 'verification_failed'))
                continue
            if not image.is_deleted:
                history = version_history(IMAGE, image.public_id)        # newest first, already verified
                copy = _image_copy(image, manifest)
                copy.recorded_at = history[-1]['created_at']
                copy.modified_at = history[0]['created_at'] if len(history) > 1 else None
                result.images.append(copy)
        failures.extend((kind, rid, 'missing_row') for kind, rid in sorted(
            key for key, (parent, _owner) in rt.record_links.items()
            if key[0] in (ENTRY, IMAGE) and parent == patient.public_id and key[1] not in present))
        result.withheld = len(failures)
        db.session.rollback()
    _report_all(failures, owner_public_id)
    return result


def owned_patient_ids(owner_public_id: str, limit: int) -> list[str]:
    """Public IDs of the doctor's non-deleted patients, newest first (owner-scoped SQL; the
    caller verifies each patient through patient_overview before using any content)."""
    owner = db.session.execute(select(User).where(User.public_id == owner_public_id)).scalar_one()
    return list(db.session.execute(select(Patient.public_id).where(
        Patient.owner_id == owner.id, Patient.is_deleted.is_(False)).order_by(Patient.id.desc()).limit(limit)).scalars())
