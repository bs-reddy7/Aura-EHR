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

from ..models import ClinicalEntry, Patient, RecordVersion, User, db
from .auth_state import check_user
from .entry_types import TYPES, display_rows, display_value, entry_title
from .records import ENTRY, RecordIntegrityError, safe_public_id, verify_entry, verify_patient, version_history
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
            result.append(SimpleNamespace(public_id=patient.public_id, full_name=patient.full_name))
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
        missing = sorted(eid for eid, parent in rt.entry_parents.items()
                         if parent == patient.public_id and eid not in present)
        failures.extend((ENTRY, eid, 'missing_row') for eid in missing)
        result = SimpleNamespace(patient=_patient_copy(patient),
                                 sections=[(TYPES[k], sections[k]) for k in TYPES],
                                 withheld=len(failures))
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
