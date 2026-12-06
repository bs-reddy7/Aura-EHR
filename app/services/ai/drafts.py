"""Physician-reviewed AI documentation drafts (authenticated state, never clinical records).

Each draft is a chain of signed versions (record_type ``ai_draft``) binding: owner, patient,
author, status, title, body, provider, model, demo flag, the exact source record versions
the output cited, unsupported citations, expiry and (once approved) the created note. The
row's status and expiry must equal the latest signed version and the audited state, so
editing the database cannot approve, resurrect, re-own or re-source a draft.

Approval (one audited transaction under the writer lock): session + owner → patient verified
→ draft verified → state is pending, unexpired, expected version → every cited source is still
the current verified version (else 409) → conditional UPDATE ... WHERE status='pending' AND
current_version_no=? must affect exactly one row → an ordinary signed clinical note is created
through records.insert_entry_in_tx with provenance ``ai-assisted`` and the draft ID, provider,
model and source versions in its signed payload → approved draft version → audit → checkpoint.
"""
from __future__ import annotations

import uuid
from datetime import date, timedelta
from types import SimpleNamespace

from flask import current_app
from sqlalchemy import select, update

from ...models import AIDraft, ClinicalEntry, User, db
from .. import clock
from ..access import _patient_copy, _report_all, owned_patient
from ..entry_types import validate_entry
from ..records import (AI_ASSISTED_PROVENANCE, ENTRY, RecordIntegrityError, StaleRecord, _append_version,
                       _check_request_identity, _deny, _verify_chain, insert_entry_in_tx, safe_public_id,
                       verify_entry)
from ..transactions import audited_write, refresh_if_changed
from ..verification import get_runtime
from .providers import provider_label

DRAFT = 'ai_draft'
BODY_MAX = 8000


def verify_draft(draft, patient, owner, expected, keys) -> dict:
    """Verify the draft chain; returns the latest signed draft data."""
    if draft.patient_id != patient.id:
        raise RecordIntegrityError('invalid draft binding')

    def matches(payloads):
        data = payloads[-1]['data']
        return (data['status'] == draft.status and data['expires_at'] == draft.expires_at
                and data['patient_public_id'] == patient.public_id and data['owner_public_id'] == owner.public_id)

    payloads = _verify_chain(DRAFT, draft.public_id, draft.current_version_no,
                             {'owner_public_id': owner.public_id, 'patient_public_id': patient.public_id,
                              'author_public_id': owner.public_id}, matches, expected, keys)
    return payloads[-1]['data']


def _copy(draft, data: dict) -> SimpleNamespace:
    expired = data['status'] == 'pending' and clock.now_iso() >= data['expires_at']
    return SimpleNamespace(public_id=draft.public_id, current_version_no=draft.current_version_no,
                           status=data['status'], expired=expired, title=data['title'], body=data['body'],
                           kind=data['kind'], provider=data['provider'], provider_label=provider_label(data['provider']),
                           model=data['model'], demo=data['demo'],
                           sources=data['sources'], unsupported=data['unsupported'], expires_at=data['expires_at'],
                           approved_entry_public_id=data.get('approved_entry_public_id'),
                           patient_public_id=data['patient_public_id'])


def _clean(title: str, body: str) -> tuple[str, str]:
    _day, clean = validate_entry('note', date.today().isoformat(), {'note_title': title, 'note_body': body})
    return clean['note_title'], clean['note_body']


def create_draft(owner_public_id: str, patient_public_id: str, result) -> str | None:
    """Store a validated gateway draft result as a pending, signed draft."""
    title = (result.title or 'Documentation draft')[:160]
    body = '\n\n'.join(f'{item.heading}\n{item.text}' for item in result.items)[:BODY_MAX] or 'No content generated.'
    title, body = _clean(title, body)
    cited, seen = [], set()
    for item in result.items:
        for src in item.sources:
            if src.public_id not in seen:
                seen.add(src.public_id)
                cited.append({'alias': src.alias, 'record_type': src.record_type, 'public_id': src.public_id,
                              'version_no': src.version_no})
    with audited_write() as tx:
        owner = db.session.execute(select(User).where(User.public_id == owner_public_id)).scalar_one()
        _check_request_identity(tx, owner)
        patient = owned_patient(owner_public_id, patient_public_id, report=False)
        if patient is None:
            _deny(tx, owner_public_id, 'patient', patient_public_id)
            return None
        sources = [{'alias': 'patient', 'record_type': 'patient', 'public_id': patient.public_id,
                    'version_no': patient.current_version_no}] + cited
        expires = clock.iso(clock.utcnow() + timedelta(hours=int(current_app.config['AI_DRAFT_TTL_HOURS'])))
        draft = AIDraft(public_id=str(uuid.uuid4()), patient_id=patient.id, status='pending',
                        expires_at=expires, current_version_no=1)
        db.session.add(draft)
        db.session.flush()
        data = {'patient_public_id': patient.public_id, 'owner_public_id': owner.public_id, 'status': 'pending',
                'title': title, 'body': body, 'kind': result.kind, 'provider': result.provider.name,
                'model': result.provider.model, 'demo': result.provider.demo, 'sources': sources,
                'unsupported': sorted({a for i in result.items for a in i.unsupported}), 'expires_at': expires,
                'approved_entry_public_id': None}
        _append_version(tx, record_type=DRAFT, public_id=draft.public_id, version_no=1, owner=owner,
                        patient_public_id=patient.public_id, action='created', data=data, audit_action='AI_DRAFT_CREATED')
        return draft.public_id


def _load(owner_public_id, patient_public_id, draft_public_id):
    """(owner, patient, draft row, data) for an owned, verified draft, or None. Raises
    RecordIntegrityError on verification failure. Caller holds the writer lock."""
    rt = get_runtime()
    owner = db.session.execute(select(User).where(User.public_id == owner_public_id)).scalar_one()
    patient = owned_patient(owner_public_id, patient_public_id, report=False)
    if patient is None:
        return None
    draft = db.session.execute(select(AIDraft).where(AIDraft.patient_id == patient.id,
                                                     AIDraft.public_id == draft_public_id)).scalar_one_or_none()
    if draft is None:
        return owner, patient, None, None
    return owner, patient, draft, verify_draft(draft, patient, owner, rt.expected, rt.keys)


def owned_draft(owner_public_id: str, patient_public_id: str, draft_public_id: str):
    """(patient copy, draft copy) or None. Unverifiable drafts are withheld and reported."""
    rt = get_runtime()
    failures, result = [], None
    with rt.writer.hold():
        db.session.rollback()
        refresh_if_changed(rt)
        try:
            loaded = _load(owner_public_id, patient_public_id, draft_public_id)
            if loaded is not None and loaded[2] is not None:
                result = (_patient_copy(loaded[1]), _copy(loaded[2], loaded[3]))
        except RecordIntegrityError:
            failures.append((DRAFT, safe_public_id(draft_public_id) or 'invalid', 'verification_failed'))
        db.session.rollback()
    _report_all(failures, owner_public_id)
    return result


def list_drafts(owner_public_id: str, patient_public_id: str | None = None) -> tuple[list, int]:
    """Verified drafts of the doctor's non-deleted patients (optionally one patient), newest
    first, and the number withheld by verification."""
    from ...models import Patient
    rt = get_runtime()
    failures, out = [], []
    with rt.writer.hold():
        db.session.rollback()
        refresh_if_changed(rt)
        owner = db.session.execute(select(User).where(User.public_id == owner_public_id)).scalar_one()
        query = (select(AIDraft, Patient).join(Patient, AIDraft.patient_id == Patient.id)
                 .where(Patient.owner_id == owner.id, Patient.is_deleted.is_(False)).order_by(AIDraft.id.desc()))
        if patient_public_id is not None:
            query = query.where(Patient.public_id == patient_public_id)
        for draft, patient in db.session.execute(query).all():
            try:
                owned = owned_patient(owner_public_id, patient.public_id, report=False)
                if owned is None:
                    continue
                data = verify_draft(draft, owned, owner, rt.expected, rt.keys)
            except RecordIntegrityError:
                failures.append((DRAFT, draft.public_id, 'verification_failed'))
                continue
            copy = _copy(draft, data)
            copy.patient_name = owned.full_name
            out.append(copy)
        db.session.rollback()
    _report_all(failures, owner_public_id)
    return out, len(failures)


def _change(owner_public_id, patient_public_id, draft_public_id, expected_version, mutate):
    with audited_write() as tx:
        owner = db.session.execute(select(User).where(User.public_id == owner_public_id)).scalar_one()
        _check_request_identity(tx, owner)
        loaded = _load(owner_public_id, patient_public_id, draft_public_id)
        if loaded is None:
            _deny(tx, owner_public_id, 'patient', patient_public_id)
            return None
        owner, patient, draft, data = loaded
        if draft is None:
            tx.audit(action='AI_DRAFT_ACCESS_DENIED', outcome='denied', actor_public_id=owner_public_id,
                     target_type=DRAFT, target_public_id=safe_public_id(draft_public_id),
                     patient_public_id=patient.public_id)
            return None
        if (data['status'] != 'pending' or clock.now_iso() >= data['expires_at']
                or draft.current_version_no != expected_version):
            raise StaleRecord()
        return mutate(tx, owner, patient, draft, dict(data))


def _append_draft(tx, owner, patient, draft, data, action):
    _append_version(tx, record_type=DRAFT, public_id=draft.public_id, version_no=draft.current_version_no,
                    owner=owner, patient_public_id=patient.public_id, action=action, data=data,
                    audit_action='AI_DRAFT_' + action.upper())


def edit_draft(owner_public_id, patient_public_id, draft_public_id, expected_version, *, title, body):
    title, body = _clean(title, body)

    def mutate(tx, owner, patient, draft, data):
        data.update(title=title, body=body)
        draft.current_version_no += 1
        _append_draft(tx, owner, patient, draft, data, 'updated')
        return True
    return _change(owner_public_id, patient_public_id, draft_public_id, expected_version, mutate)


def reject_draft(owner_public_id, patient_public_id, draft_public_id, expected_version):
    def mutate(tx, owner, patient, draft, data):
        draft.status = data['status'] = 'rejected'
        draft.current_version_no += 1
        _append_draft(tx, owner, patient, draft, data, 'rejected')
        return True
    return _change(owner_public_id, patient_public_id, draft_public_id, expected_version, mutate)


def approve_draft(owner_public_id, patient_public_id, draft_public_id, expected_version):
    """Returns the new clinical note's public ID, None if not accessible; raises StaleRecord
    (409) for any state, expiry, version or source-version conflict."""
    rt = get_runtime()

    def mutate(tx, owner, patient, draft, data):
        for src in data['sources']:
            if src['record_type'] == 'patient':
                if src['public_id'] != patient.public_id or patient.current_version_no != src['version_no']:
                    raise StaleRecord()
                continue
            if src['record_type'] != ENTRY:
                raise StaleRecord()
            entry = db.session.execute(select(ClinicalEntry).where(
                ClinicalEntry.patient_id == patient.id, ClinicalEntry.public_id == src['public_id'])).scalar_one_or_none()
            if entry is None:
                raise StaleRecord()
            verify_entry(entry, patient, owner, rt.expected, rt.keys)
            if entry.is_deleted or entry.current_version_no != src['version_no']:
                raise StaleRecord()
        claimed = db.session.execute(
            update(AIDraft).where(AIDraft.id == draft.id, AIDraft.status == 'pending',
                                  AIDraft.current_version_no == expected_version)
            .values(status='approved', current_version_no=expected_version + 1)
            .execution_options(synchronize_session='fetch'))
        if claimed.rowcount != 1:
            raise StaleRecord()
        note = insert_entry_in_tx(
            tx, owner, patient, 'note', effective_date=date.today().isoformat(),
            values={'note_title': data['title'], 'note_body': data['body']}, provenance=AI_ASSISTED_PROVENANCE,
            extra={'ai': {'draft': draft.public_id, 'provider': data['provider'], 'model': data['model'],
                          'demo': data['demo'], 'sources': [{k: s[k] for k in ('record_type', 'public_id', 'version_no')}
                                                            for s in data['sources']]}})
        data.update(status='approved', approved_entry_public_id=note.public_id)
        _append_draft(tx, owner, patient, draft, data, 'approved')
        return note.public_id
    return _change(owner_public_id, patient_public_id, draft_public_id, expected_version, mutate)
