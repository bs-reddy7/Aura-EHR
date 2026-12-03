"""Hash-chained, HMAC-authenticated audit log (shared by authentication and, from
Milestone 3, clinical records).

``mac_n = HMAC(audit_key, AURA-AUD-v1, canonical(event_n including seq and prev_mac))``.
Appending is only allowed inside ``transactions.audited_write`` (writer lock held).
Details must never contain secrets, tokens, passwords or patient data.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from sqlalchemy import func, select

from ..models import AuditEvent, db
from ..security.keys import KeyRing, fingerprint
from . import clock
from .integrity import DOMAIN_AUDIT, canonical, mac, verify_mac

GENESIS_MAC = "0" * 64
MAX_DETAILS_BYTES = 2048

FIELDS = (
    "seq",
    "ts",
    "actor_public_id",
    "action",
    "outcome",
    "target_type",
    "target_public_id",
    "patient_public_id",
    "owner_public_id",
    "version_no",
    "version_mac_digest",
    "details",
    "prev_mac",
    "key_id",
)


def event_payload(event: AuditEvent) -> dict:
    return {name: getattr(event, name) for name in FIELDS}


def verify_event(keys: KeyRing, event: AuditEvent) -> bool:
    return verify_mac(keys.audit, DOMAIN_AUDIT, event_payload(event), event.mac)


def head() -> AuditEvent | None:
    return db.session.execute(
        select(AuditEvent).order_by(AuditEvent.seq.desc()).limit(1)
    ).scalar_one_or_none()


def head_tuple() -> tuple[int, str]:
    event = head()
    return (event.seq, event.mac) if event else (0, GENESIS_MAC)


def append(
    keys: KeyRing,
    *,
    action: str,
    outcome: str,
    actor_public_id: str | None = None,
    target_type: str | None = None,
    target_public_id: str | None = None,
    version_no: int | None = None,
    version_mac_digest: str | None = None,
    patient_public_id: str | None = None,
    owner_public_id: str | None = None,
    details: dict | None = None,
) -> AuditEvent:
    details_json = canonical(details or {}).decode("utf-8")
    if len(details_json.encode("utf-8")) > MAX_DETAILS_BYTES:
        raise ValueError("audit details too large")
    seq, prev_mac = head_tuple()
    event = AuditEvent(
        seq=seq + 1,
        ts=clock.now_iso(),
        actor_public_id=actor_public_id,
        action=action,
        outcome=outcome,
        target_type=target_type,
        target_public_id=target_public_id,
        patient_public_id=patient_public_id,
        owner_public_id=owner_public_id,
        version_no=version_no,
        version_mac_digest=version_mac_digest,
        details=details_json,
        prev_mac=prev_mac,
        key_id=fingerprint(keys.audit),
    )
    event.mac = mac(keys.audit, DOMAIN_AUDIT, event_payload(event))
    db.session.add(event)
    db.session.flush()
    return event


@dataclass
class ChainReport:
    ok: bool
    count: int
    head_seq: int
    head_mac: str
    error: str | None
    macs_by_seq: dict[int, str]
    state_events: list[AuditEvent]


def verify_chain(keys: KeyRing) -> ChainReport:
    """Walk the whole chain: contiguous sequence numbers, valid MACs, correct linkage."""
    count = db.session.execute(select(func.count(AuditEvent.seq))).scalar_one()
    expected_seq, prev = 1, GENESIS_MAC
    macs: dict[int, str] = {}
    state_events: list[AuditEvent] = []
    for event in db.session.execute(select(AuditEvent).order_by(AuditEvent.seq)).scalars():
        error = None
        if event.seq != expected_seq:
            error = f"audit sequence gap: expected {expected_seq}, found {event.seq}"
        elif event.prev_mac != prev:
            error = f"audit chain broken at seq {event.seq}"
        elif not verify_event(keys, event):
            error = f"audit MAC invalid at seq {event.seq}"
        else:
            try:
                json.loads(event.details)
            except ValueError:
                error = f"audit details malformed at seq {event.seq}"
        if error:
            return ChainReport(False, count, expected_seq - 1, prev, error, macs, state_events)
        macs[event.seq] = event.mac
        if event.version_mac_digest is not None:
            state_events.append(event)
        expected_seq, prev = event.seq + 1, event.mac
    return ChainReport(True, count, expected_seq - 1, prev, None, macs, state_events)
