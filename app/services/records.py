"""Authenticated clinical record versions (patients and typed clinical entries).

All clinical writes use ``audited_write``: the current row, an append-only signed version
and an audit event carrying ``(version_no, sha256(version MAC))`` are written in one
transaction, then checkpointed. Reads verify the complete version chain, the bindings
(record identity, type, patient, owner, author), the current-row snapshot and the latest
authenticated audit state before anything is disclosed or modified.
"""
import contextvars
import json
import logging
import unicodedata
import uuid
from contextlib import contextmanager
from datetime import date

from flask import g, has_request_context
from sqlalchemy import select

from ..models import ClinicalEntry, Patient, PatientImage, RecordVersion, User, UserSession, db
from ..security.keys import fingerprint
from . import clock, images
from .auth_state import check_session, check_user
from .entry_types import ALL_FIELDS, TYPES, validate_entry
from .integrity import canonical, mac, sha256_hex, verify_mac
from .transactions import CheckpointPersistenceError, IntegrityLockdown, audited_write
from .verification import get_runtime

DOMAIN = 'AURA-CLINICAL-VERSION-v1'
GENESIS = '0' * 64
PAYLOAD_SCHEMA = 1
ENTRY = 'clinical_entry'
IMAGE = 'patient_image'
DEMO_PROVENANCE = 'curated-demo-v1'
CHANNEL_WEB = 'web'
CHANNEL_CLI = 'operator-cli'
log = logging.getLogger(__name__)

# Set only by the operator seeding CLI (no HTTP request exists there). Holds the
# provenance label written to seeded rows.
_operator_provenance: contextvars.ContextVar = contextvars.ContextVar('aura_operator_provenance', default=None)


class RecordIntegrityError(RuntimeError):
    pass


class StaleRecord(ValueError):
    pass


def safe_public_id(value: str) -> str | None:
    try:
        parsed = uuid.UUID(value)
        return str(parsed) if str(parsed) == value else None
    except (ValueError, TypeError, AttributeError):
        return None


@contextmanager
def operator_seed_context(provenance: str = DEMO_PROVENANCE):
    """Allow writes outside an HTTP request for the operator seeding CLI only."""
    token = _operator_provenance.set(provenance)
    try:
        yield
    finally:
        _operator_provenance.reset(token)


def _check_request_identity(tx, owner):
    check_user(tx.rt.keys, tx.rt.expected, owner)
    if not has_request_context():
        # The operator CLI acts for a verified, confirmed doctor; nothing else may write
        # clinical data without an authenticated session.
        if _operator_provenance.get() is None or not owner.email_confirmed_at:
            raise IntegrityLockdown('authenticated session required')
        return
    if not g.get('auth_session'):
        raise IntegrityLockdown('authenticated session required')
    current = db.session.execute(select(UserSession).where(
        UserSession.public_id == g.auth_session.public_id, UserSession.user_id == owner.id)).scalar_one_or_none()
    if current is None:
        raise IntegrityLockdown('authenticated session unavailable')
    check_session(tx.rt.keys, tx.rt.expected, current, owner)
    now = clock.now_iso()
    if (current.revoked_at or current.credential_version != owner.credential_version
            or now >= current.idle_expires_at or now >= current.absolute_expires_at or not owner.email_confirmed_at):
        raise IntegrityLockdown('authenticated session expired or revoked')


def _provenance() -> str:
    return 'user' if has_request_context() else (_operator_provenance.get() or 'user')


AI_ASSISTED_PROVENANCE = 'ai-assisted'


def _curated_marker(curated) -> dict | None:
    """The signed curated-dataset marker ({dataset digest, item}). Honoured only for the
    operator seeding CLI (no HTTP request, operator context active); ignored otherwise."""
    if curated is None or has_request_context() or _operator_provenance.get() is None:
        return None
    if (not isinstance(curated, dict) or set(curated) != {'dataset', 'item'}
            or not isinstance(curated['dataset'], str) or len(curated['dataset']) != 64
            or not isinstance(curated['item'], str) or not 1 <= len(curated['item']) <= 32):
        raise ValueError('invalid curated marker')
    return {'dataset': curated['dataset'], 'item': curated['item']}


def _edit_provenance(current: str) -> str:
    """Any browser edit makes a record user-authored, so it loses curated (and therefore
    external-inference) status. Operator seeding revisions keep their provenance."""
    return current if not has_request_context() else 'user'


def _channel() -> str:
    """Recorded in every clinical audit event. The operator path is never active inside an
    HTTP request, whatever the request contains (see _check_request_identity)."""
    return CHANNEL_WEB if has_request_context() else CHANNEL_CLI


# --------------------------------------------------------------------------- shared chain

def _verify_chain(record_type: str, public_id: str, current_version_no: int, bindings: dict,
                  snapshot, expected: dict, keys) -> list[dict]:
    """Verify every version of one record and return the decoded payloads (oldest first).

    ``bindings`` are payload fields that must hold in *every* version (identity, type,
    patient, owner, author). ``snapshot`` is either the dict the latest ``data`` must equal,
    or a callable receiving all payloads that returns True when the current row matches."""
    versions = db.session.execute(select(RecordVersion).where(
        RecordVersion.record_type == record_type, RecordVersion.record_public_id == public_id
    ).order_by(RecordVersion.version_no)).scalars().all()
    prev = GENESIS
    payloads = []
    try:
        if len(versions) != current_version_no or not versions:
            raise RecordIntegrityError('missing version')
        for number, version in enumerate(versions, 1):
            payload = json.loads(version.payload)
            payloads.append(payload)
            if (version.version_no != number or version.prev_mac != prev
                    or payload['version_no'] != number or payload['prev_mac'] != prev
                    or payload['schema_version'] != PAYLOAD_SCHEMA
                    or payload['record_public_id'] != public_id or payload['record_type'] != record_type
                    or any(payload[k] != v for k, v in bindings.items())
                    or payload['created_at'] != version.created_at
                    or payload['key_id'] != version.key_id or version.key_id != fingerprint(keys.record)
                    or not verify_mac(keys.record, DOMAIN, payload, version.mac)):
                raise RecordIntegrityError('invalid version')
            prev = version.mac
        if not (snapshot(payloads) if callable(snapshot) else payloads[-1]['data'] == snapshot):
            raise RecordIntegrityError('current state mismatch')
        if expected.get((record_type, public_id)) != (current_version_no, sha256_hex(prev)):
            raise RecordIntegrityError('stale or unaudited state')
    except (ValueError, KeyError, TypeError, AttributeError):
        raise RecordIntegrityError('malformed version') from None
    return payloads


def _append_version(tx, *, record_type: str, public_id: str, version_no: int, owner, patient_public_id: str,
                    action: str, data: dict, audit_action: str, extra: dict | None = None, details: dict | None = None):
    prior = db.session.execute(select(RecordVersion).where(RecordVersion.record_type == record_type,
        RecordVersion.record_public_id == public_id).order_by(RecordVersion.version_no.desc()).limit(1)).scalar_one_or_none()
    previous = prior.mac if prior else GENESIS
    now = clock.now_iso()
    payload = {'record_type': record_type, 'record_public_id': public_id, 'schema_version': PAYLOAD_SCHEMA,
               'owner_public_id': owner.public_id, 'patient_public_id': patient_public_id,
               'version_no': version_no, 'prev_mac': previous, 'author_public_id': owner.public_id,
               'created_at': now, 'action': action, 'key_id': fingerprint(tx.rt.keys.record),
               'data': data, **(extra or {})}
    signature = mac(tx.rt.keys.record, DOMAIN, payload)
    db.session.add(RecordVersion(record_type=record_type, record_public_id=public_id, version_no=version_no,
        payload=canonical(payload).decode('utf-8'), mac=signature, key_id=payload['key_id'],
        prev_mac=previous, created_at=now))
    db.session.flush()
    tx.audit(action=audit_action, outcome='success', actor_public_id=owner.public_id,
             target_type=record_type, target_public_id=public_id, patient_public_id=patient_public_id,
             owner_public_id=owner.public_id, version_no=version_no, version_mac_digest=sha256_hex(signature),
             details={**(details or {}), 'channel': _channel()})


def version_history(record_type: str, public_id: str) -> list[dict]:
    """Decoded versions, newest first. Call only after the record chain was verified."""
    versions = db.session.execute(select(RecordVersion).where(RecordVersion.record_type == record_type,
        RecordVersion.record_public_id == public_id).order_by(RecordVersion.version_no.desc())).scalars().all()
    return [json.loads(v.payload) for v in versions]


# --------------------------------------------------------------------------- patients

def validate_patient(full_name: str, date_of_birth: str) -> tuple[str, str]:
    name = unicodedata.normalize('NFC', (full_name or '').strip())
    if not 2 <= len(name) <= 120 or any(ord(c) < 32 or ord(c) == 127 for c in name):
        raise ValueError('Enter a name between 2 and 120 characters.')
    try:
        dob = date.fromisoformat(date_of_birth)
    except (TypeError, ValueError):
        raise ValueError('Enter a valid date of birth.') from None
    if dob > date.today():
        raise ValueError('Date of birth cannot be in the future.')
    return name, dob.isoformat()


def patient_snapshot(patient, owner):
    return {'full_name': patient.full_name, 'date_of_birth': patient.date_of_birth,
            'provenance': patient.provenance, 'is_deleted': patient.is_deleted,
            'owner_public_id': owner.public_id}


def verify_patient(patient, owner, expected, keys) -> list[dict]:
    """Verify a patient; returns the signed payloads (oldest first)."""
    return _verify_chain('patient', patient.public_id, patient.current_version_no,
                  {'owner_public_id': owner.public_id, 'patient_public_id': patient.public_id,
                   'author_public_id': owner.public_id},
                  patient_snapshot(patient, owner), expected, keys)


def _append_patient(tx, patient, owner, action, curated=None):
    marker = _curated_marker(curated)
    _append_version(tx, record_type='patient', public_id=patient.public_id, version_no=patient.current_version_no,
                    owner=owner, patient_public_id=patient.public_id, action=action,
                    data=patient_snapshot(patient, owner), audit_action='PATIENT_' + action.upper(),
                    extra={'curated': marker} if marker else None)


def create_patient(owner_public_id: str, *, full_name: str, date_of_birth: str, curated=None) -> str:
    name, dob = validate_patient(full_name, date_of_birth)
    with audited_write() as tx:
        owner = db.session.execute(select(User).where(User.public_id == owner_public_id)).scalar_one()
        _check_request_identity(tx, owner)
        patient = Patient(public_id=str(uuid.uuid4()), owner_id=owner.id, full_name=name,
                          date_of_birth=dob, provenance=_provenance(), is_deleted=False, current_version_no=1)
        db.session.add(patient)
        db.session.flush()
        _append_patient(tx, patient, owner, 'created', curated)
        return patient.public_id


def change_patient(owner_public_id: str, patient_public_id: str, expected_version: int, *,
                   full_name: str | None = None, date_of_birth: str | None = None, delete: bool = False):
    from .access import owned_patient
    values = None if delete else validate_patient(full_name, date_of_birth)
    with audited_write() as tx:
        owner = db.session.execute(select(User).where(User.public_id == owner_public_id)).scalar_one()
        _check_request_identity(tx, owner)
        patient = owned_patient(owner_public_id, patient_public_id, report=False)
        if patient is None:
            tx.audit(action='PATIENT_ACCESS_DENIED', outcome='denied', actor_public_id=owner_public_id,
                     target_type='patient', target_public_id=safe_public_id(patient_public_id))
            return False
        if patient.current_version_no != expected_version:
            raise StaleRecord()
        if delete:
            patient.is_deleted = True
        else:
            patient.full_name, patient.date_of_birth = values
            patient.provenance = _edit_provenance(patient.provenance)
        patient.current_version_no += 1
        _append_patient(tx, patient, owner, 'deleted' if delete else 'updated')
        return True


# --------------------------------------------------------------------------- clinical entries

def entry_fields(entry) -> dict:
    return {f.name: getattr(entry, f.name) for f in TYPES[entry.entry_type].fields}


def entry_snapshot(entry, patient, owner) -> dict:
    return {'entry_type': entry.entry_type, 'patient_public_id': patient.public_id,
            'owner_public_id': owner.public_id, 'effective_date': entry.effective_date,
            'provenance': entry.provenance, 'is_deleted': entry.is_deleted, 'fields': entry_fields(entry)}


def verify_entry(entry, patient, owner, expected, keys) -> list[dict]:
    """Raise RecordIntegrityError unless the entry is authentic, current and bound to
    this patient and owner. Columns of other entry types must be empty. Returns the
    signed payloads (oldest first)."""
    spec = TYPES.get(entry.entry_type)
    if spec is None or entry.patient_id != patient.id:
        raise RecordIntegrityError('invalid entry binding')
    own = {f.name for f in spec.fields}
    if any(getattr(entry, name) is not None for name in ALL_FIELDS if name not in own):
        raise RecordIntegrityError('foreign columns populated')
    return _verify_chain(ENTRY, entry.public_id, entry.current_version_no,
                  {'owner_public_id': owner.public_id, 'patient_public_id': patient.public_id,
                   'author_public_id': owner.public_id, 'entry_type': entry.entry_type},
                  entry_snapshot(entry, patient, owner), expected, keys)


def _append_entry(tx, entry, patient, owner, action, extra=None):
    _append_version(tx, record_type=ENTRY, public_id=entry.public_id, version_no=entry.current_version_no,
                    owner=owner, patient_public_id=patient.public_id, action=action,
                    data=entry_snapshot(entry, patient, owner), audit_action='ENTRY_' + action.upper(),
                    extra={'entry_type': entry.entry_type, **(extra or {})}, details={'entry_type': entry.entry_type})


def insert_entry_in_tx(tx, owner, patient, entry_type: str, *, effective_date: str, values: dict,
                       provenance: str, extra: dict | None = None):
    """Validate and create an entry inside the caller's audited transaction (the caller has
    already verified the session, owner and patient). Shared by create_entry and AI draft
    approval so there is exactly one clinical write path."""
    day, clean = validate_entry(entry_type, effective_date, values, not_before=patient.date_of_birth)
    entry = ClinicalEntry(public_id=str(uuid.uuid4()), patient_id=patient.id, entry_type=entry_type,
                          effective_date=day, provenance=provenance, is_deleted=False,
                          current_version_no=1, **clean)
    db.session.add(entry)
    db.session.flush()
    _append_entry(tx, entry, patient, owner, 'created', extra)
    return entry


DENIED_ACTIONS = {'patient': 'PATIENT_ACCESS_DENIED', ENTRY: 'ENTRY_ACCESS_DENIED', IMAGE: 'IMAGE_ACCESS_DENIED'}


def _deny(tx, owner_public_id, target_type, public_id, patient_public_id=None):
    tx.audit(action=DENIED_ACTIONS[target_type],
             outcome='denied', actor_public_id=owner_public_id, target_type=target_type,
             target_public_id=safe_public_id(public_id),
             patient_public_id=safe_public_id(patient_public_id) if patient_public_id else None)


def create_entry(owner_public_id: str, patient_public_id: str, entry_type: str, *,
                 effective_date: str, values: dict, curated=None) -> str | None:
    """Create a typed entry. Returns its public ID, or None if the patient is not owned."""
    from .access import owned_patient
    if entry_type not in TYPES:
        raise ValueError('unknown entry type')
    with audited_write() as tx:
        owner = db.session.execute(select(User).where(User.public_id == owner_public_id)).scalar_one()
        _check_request_identity(tx, owner)
        patient = owned_patient(owner_public_id, patient_public_id, report=False)
        if patient is None:
            _deny(tx, owner_public_id, 'patient', patient_public_id)
            return None
        marker = _curated_marker(curated)
        entry = insert_entry_in_tx(tx, owner, patient, entry_type, effective_date=effective_date, values=values,
                                   provenance=_provenance(), extra={'curated': marker} if marker else None)
        return entry.public_id


def change_entry(owner_public_id: str, patient_public_id: str, entry_public_id: str, expected_version: int, *,
                 effective_date: str | None = None, values: dict | None = None, delete: bool = False,
                 curated=None) -> bool:
    """Update or tombstone an entry. False if the patient or entry is not accessible."""
    from .access import owned_patient
    with audited_write() as tx:
        owner = db.session.execute(select(User).where(User.public_id == owner_public_id)).scalar_one()
        _check_request_identity(tx, owner)
        patient = owned_patient(owner_public_id, patient_public_id, report=False)
        if patient is None:
            _deny(tx, owner_public_id, 'patient', patient_public_id)
            return False
        entry = db.session.execute(select(ClinicalEntry).where(
            ClinicalEntry.patient_id == patient.id,
            ClinicalEntry.public_id == entry_public_id)).scalar_one_or_none()
        if entry is None:
            _deny(tx, owner_public_id, ENTRY, entry_public_id, patient.public_id)
            return False
        verify_entry(entry, patient, owner, tx.rt.expected, tx.rt.keys)
        if entry.is_deleted:
            _deny(tx, owner_public_id, ENTRY, entry_public_id, patient.public_id)
            return False
        if entry.current_version_no != expected_version:
            raise StaleRecord()
        if delete:
            entry.is_deleted = True
        else:
            day, clean = validate_entry(entry.entry_type, effective_date, values or {},
                                        not_before=patient.date_of_birth)
            entry.effective_date = day
            for name, value in clean.items():
                setattr(entry, name, value)
            entry.provenance = _edit_provenance(entry.provenance)
        entry.current_version_no += 1
        marker = _curated_marker(curated)
        _append_entry(tx, entry, patient, owner, 'deleted' if delete else 'updated',
                      {'curated': marker} if marker else None)
        return True


# --------------------------------------------------------------------------- medical images

# Manifest fields describing the stored bytes; they may never change between versions.
IMAGE_CONTENT_FIELDS = ('stored_name', 'mime_type', 'byte_length', 'width', 'height', 'sha256')


def validate_caption(value) -> str:
    text = unicodedata.normalize('NFC', value if isinstance(value, str) else '').strip()
    if any(ord(c) < 32 or ord(c) == 127 for c in text):
        raise ValueError('Remove control characters from the caption.')
    if len(text) > images.MAX_CAPTION:
        raise ValueError(f'Use at most {images.MAX_CAPTION} characters.')
    return text


def verify_image(image, patient, owner, expected, keys, *, content: bool = False):
    """Verify an image manifest chain (and optionally the stored bytes).

    Returns ``(manifest, data)`` where ``data`` is the verified file content or None.
    Raises RecordIntegrityError for any manifest, binding, freshness or content failure.
    """
    if image.patient_id != patient.id:
        raise RecordIntegrityError('invalid image binding')

    def current_matches(payloads):
        latest = payloads[-1]['data']
        first = payloads[0]['data']
        return (all(p['data'][k] == first[k] for p in payloads for k in IMAGE_CONTENT_FIELDS)
                and latest['stored_name'] == image.stored_name and latest['is_deleted'] == image.is_deleted
                and latest['patient_public_id'] == patient.public_id and latest['owner_public_id'] == owner.public_id
                and images.MIME_EXT.get(latest['mime_type']) == '.' + image.stored_name.rsplit('.', 1)[-1]
                and isinstance(latest['byte_length'], int) and isinstance(latest['sha256'], str))

    payloads = _verify_chain(IMAGE, image.public_id, image.current_version_no,
                             {'owner_public_id': owner.public_id, 'patient_public_id': patient.public_id,
                              'author_public_id': owner.public_id},
                             current_matches, expected, keys)
    manifest = payloads[-1]['data']
    data = None
    if content:
        try:
            data = images.read_verified(manifest['stored_name'], manifest['byte_length'], manifest['sha256'])
        except images.ContentMismatch:
            raise RecordIntegrityError('image content') from None
    return manifest, data


def _append_image(tx, image, patient, owner, action, manifest):
    _append_version(tx, record_type=IMAGE, public_id=image.public_id, version_no=image.current_version_no,
                    owner=owner, patient_public_id=patient.public_id, action=action, data=manifest,
                    audit_action='IMAGE_' + action.upper())


def create_image(owner_public_id: str, patient_public_id: str, *, data: bytes, caption: str) -> str | None:
    """Sanitize, stage and store an image for an owned patient. Returns its public ID, or
    None if the patient is not accessible. Raises images.ImageRejected / ValueError.

    Ordering: sanitize → stage (fsync) → transaction [verify patient → row + signed manifest
    + audit → atomic rename into images/] → commit → checkpoint. Before the rename the staged
    file is removed on any failure. After the rename the file is never deleted here: if the
    commit fails it is an unreferenced orphan (never served; listed by the operator command
    ``image-orphans``); if only the checkpoint fails the record is committed and the file is
    referenced (503 + lockdown, as for every other write).
    """
    caption = validate_caption(caption)
    clean = images.sanitize(data)
    staged = images.stage(clean.data)
    promoted = None
    try:
        with audited_write() as tx:
            owner = db.session.execute(select(User).where(User.public_id == owner_public_id)).scalar_one()
            _check_request_identity(tx, owner)
            from .access import owned_patient
            patient = owned_patient(owner_public_id, patient_public_id, report=False)
            if patient is None:
                _deny(tx, owner_public_id, 'patient', patient_public_id)
                return None
            stored_name = images.new_stored_name(clean.ext)
            image = PatientImage(public_id=str(uuid.uuid4()), patient_id=patient.id, stored_name=stored_name,
                                 is_deleted=False, current_version_no=1)
            db.session.add(image)
            db.session.flush()
            manifest = {'patient_public_id': patient.public_id, 'owner_public_id': owner.public_id,
                        'stored_name': stored_name, 'mime_type': clean.mime_type, 'byte_length': len(clean.data),
                        'width': clean.width, 'height': clean.height, 'sha256': clean.sha256,
                        'caption': caption, 'provenance': _provenance(), 'is_deleted': False}
            _append_image(tx, image, patient, owner, 'created', manifest)
            promoted = images.promote(staged, stored_name)
            return image.public_id
    except CheckpointPersistenceError:
        raise
    except BaseException:
        if promoted is not None:
            log.warning('Image upload failed after the file was placed; it is an unreferenced orphan until '
                        'reviewed with "python -m app.cli image-orphans"')
        raise
    finally:
        if promoted is None:
            staged.unlink(missing_ok=True)


def change_image(owner_public_id: str, patient_public_id: str, image_public_id: str, expected_version: int, *,
                 caption: str | None = None, delete: bool = False) -> bool:
    """Edit the caption or tombstone an image. The stored file is never modified or removed."""
    from .access import owned_patient
    new_caption = None if delete else validate_caption(caption)
    with audited_write() as tx:
        owner = db.session.execute(select(User).where(User.public_id == owner_public_id)).scalar_one()
        _check_request_identity(tx, owner)
        patient = owned_patient(owner_public_id, patient_public_id, report=False)
        if patient is None:
            _deny(tx, owner_public_id, 'patient', patient_public_id)
            return False
        image = db.session.execute(select(PatientImage).where(
            PatientImage.patient_id == patient.id, PatientImage.public_id == image_public_id)).scalar_one_or_none()
        if image is None:
            _deny(tx, owner_public_id, IMAGE, image_public_id, patient.public_id)
            return False
        manifest, _ = verify_image(image, patient, owner, tx.rt.expected, tx.rt.keys, content=True)
        if image.is_deleted:
            _deny(tx, owner_public_id, IMAGE, image_public_id, patient.public_id)
            return False
        if image.current_version_no != expected_version:
            raise StaleRecord()
        manifest = dict(manifest)
        if delete:
            image.is_deleted = manifest['is_deleted'] = True
        else:
            manifest['caption'] = new_caption
        image.current_version_no += 1
        _append_image(tx, image, patient, owner, 'deleted' if delete else 'updated', manifest)
        return True
