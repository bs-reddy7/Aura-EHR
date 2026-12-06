"""Doctor-scoped security activity for AURA Sentinel.

Visibility rule (never global audit contents):
  * events the doctor performed (actor = doctor), and
  * system events without an actor (startup reconciliation, failed sign-ins) that target the
    doctor's account or one of the doctor's clinical records, where "the doctor's records" is
    taken from the *authenticated* audit state (rt.record_links), not from editable rows.
Events by any other actor are never returned, so no other user's identifiers appear.
Only allowlisted actions are shown, and every event's MAC is verified before display;
an event that fails verification is shown as unverifiable without its details.
"""
from __future__ import annotations

import json

from sqlalchemy import and_, or_, select

from ..models import AuditEvent, db
from . import audit
from .verification import get_runtime

PAGE_SIZE = 25

CATEGORIES: dict[str, dict[str, str]] = {
    'clinical': {
        'PATIENT_CREATED': 'Patient created', 'PATIENT_UPDATED': 'Patient updated', 'PATIENT_DELETED': 'Patient deleted',
        'ENTRY_CREATED': 'Clinical entry created', 'ENTRY_UPDATED': 'Clinical entry updated',
        'ENTRY_DELETED': 'Clinical entry deleted', 'IMAGE_CREATED': 'Image uploaded',
        'IMAGE_UPDATED': 'Image caption updated', 'IMAGE_DELETED': 'Image deleted',
    },
    'access': {
        'PATIENT_ACCESS_DENIED': 'Patient access denied', 'ENTRY_ACCESS_DENIED': 'Clinical entry access denied',
        'IMAGE_ACCESS_DENIED': 'Image access denied',
    },
    'intelligence': {
        'AI_REQUEST': 'AI request', 'AI_DRAFT_CREATED': 'AI draft created', 'AI_DRAFT_UPDATED': 'AI draft edited',
        'AI_DRAFT_REJECTED': 'AI draft rejected', 'AI_DRAFT_APPROVED': 'AI draft approved as clinical note',
        'AI_DRAFT_ACCESS_DENIED': 'AI draft access denied',
    },
    'integrity': {
        'INTEGRITY_FAILURE': 'Integrity verification failed', 'RECORDS_VERIFIED': 'Manual record verification',
    },
    'authentication': {
        'USER_REGISTERED': 'Account registered', 'EMAIL_CONFIRMED': 'Email address confirmed',
        'LOGIN_SUCCESS': 'Signed in', 'LOGIN_FAILURE': 'Failed sign-in attempt',
        'LOGIN_REJECTED_UNCONFIRMED': 'Sign-in refused (email not confirmed)', 'LOGOUT': 'Signed out',
        'SESSION_CREATED': 'Session started', 'SESSION_REVOKED': 'Session ended',
        'OTHER_SESSIONS_REVOKED': 'Other sessions signed out', 'PASSWORD_CHANGED': 'Password changed',
        'PASSWORD_CHANGE_FAILED': 'Password change failed', 'PASSWORD_RESET': 'Password reset',
        'PASSWORD_RESET_REQUESTED': 'Password reset requested', 'PROFILE_UPDATED': 'Profile updated',
    },
}
LABELS = {action: label for group in CATEGORIES.values() for action, label in group.items()}
OUTCOMES = ('success', 'denied', 'failure', 'info')
SAFE_DETAIL_KEYS = ('code', 'channel', 'entry_type', 'patients', 'entries', 'images', 'problems',
                    'task', 'provider', 'external')


def doctor_record_ids(owner_public_id: str) -> set[str]:
    """Public IDs of the doctor's clinical records according to the authenticated audit state."""
    links = get_runtime().record_links
    patients = {key[1] for key, (_parent, owner) in links.items() if key[0] == 'patient' and owner == owner_public_id}
    return patients | {key[1] for key, (parent, _owner) in links.items() if parent in patients}


def security_activity(owner_public_id: str, *, category: str = '', outcome: str = '', page: int = 1):
    """Returns ``(rows, has_next, all_valid)`` for one page, newest first."""
    record_ids = sorted(doctor_record_ids(owner_public_id))
    actions = list(CATEGORIES[category]) if category in CATEGORIES else list(LABELS)
    system_targets = [AuditEvent.target_public_id == owner_public_id]
    if record_ids:
        system_targets.append(AuditEvent.target_public_id.in_(record_ids))
    query = (select(AuditEvent)
             .where(or_(AuditEvent.actor_public_id == owner_public_id,
                        and_(AuditEvent.actor_public_id.is_(None), or_(*system_targets))))
             .where(AuditEvent.action.in_(actions)))
    if outcome in OUTCOMES:
        query = query.where(AuditEvent.outcome == outcome)
    page = max(page, 1)
    events = db.session.execute(query.order_by(AuditEvent.seq.desc())
                                .offset((page - 1) * PAGE_SIZE).limit(PAGE_SIZE + 1)).scalars().all()
    keys = get_runtime().keys
    rows, all_valid = [], True
    for event in events[:PAGE_SIZE]:
        valid = audit.verify_event(keys, event)
        all_valid &= valid
        details = {}
        if valid:
            raw = json.loads(event.details)
            details = {k: raw[k] for k in SAFE_DETAIL_KEYS if k in raw}
        rows.append({
            'seq': event.seq, 'ts': event.ts, 'action': event.action, 'label': LABELS.get(event.action, event.action),
            'outcome': event.outcome, 'valid': valid,
            'actor': 'You' if event.actor_public_id == owner_public_id else 'System',
            'target_type': event.target_type if valid else None,
            'target_public_id': event.target_public_id if valid else None,
            'patient_public_id': event.patient_public_id if valid else None,
            'details': details,
        })
    return rows, len(events) > PAGE_SIZE, all_valid
