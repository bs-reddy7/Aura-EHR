"""The single write path.

``audited_write()``: writer lock → fresh transaction → consistency check against the
in-memory head/checkpoint → caller's mutations + audit events → commit → one checkpoint per
audit event (fsync) → in-memory expected state updated. A write without an audit event is
rejected. During integrity lockdown every write is refused.

``maintenance_write()``: the only unaudited write, restricted to UNSIGNED operational
columns. Session activity and idle expiry are signed and use audited writes.
"""

from __future__ import annotations

from contextlib import contextmanager

from flask import current_app

from ..models import db
from . import audit
from .integrity import sha256_hex
from .verification import CLINICAL_TYPES, IntegrityRuntime, get_runtime, verify_installation


class IntegrityLockdown(RuntimeError):
    """Writes are refused because installation integrity could not be established."""


class CheckpointPersistenceError(IntegrityLockdown):
    """Database committed, but checkpoint persistence failed; outcome needs verification."""


class Tx:
    def __init__(self, rt: IntegrityRuntime):
        self.rt = rt
        self.events: list[tuple[int, str]] = []
        self.state_updates: dict = {}
        self.record_links: dict = {}

    def audit(self, **kwargs):
        event = audit.append(self.rt.keys, **kwargs)
        self.events.append((event.seq, event.mac))
        if event.version_mac_digest is not None:
            self.state_updates[(event.target_type, event.target_public_id)] = (
                event.version_no,
                event.version_mac_digest,
            )
            if event.target_type in CLINICAL_TYPES:
                self.record_links[(event.target_type, event.target_public_id)] = (
                    event.patient_public_id,
                    event.owner_public_id,
                )
        return event

    def state_event(self, action: str, target_type: str, row, *, actor: str | None, outcome="success", details=None):
        """Audit the new authenticated state of ``row`` (must already be signed)."""
        return self.audit(
            action=action,
            outcome=outcome,
            actor_public_id=actor,
            target_type=target_type,
            target_public_id=row.public_id,
            version_no=row.state_version,
            version_mac_digest=sha256_hex(row.row_mac),
            details=details,
        )


def refresh_if_changed(rt: IntegrityRuntime | None = None) -> None:
    """Re-verify if the database head or checkpoint file changed outside this process."""
    rt = rt or get_runtime()
    if rt.lockdown_reason:
        return
    if audit.head_tuple() == rt.head and rt.store.signature() == rt.ckp_sig:
        return
    with rt.writer.hold():
        db.session.rollback()
        if audit.head_tuple() == rt.head and rt.store.signature() == rt.ckp_sig:
            return
        current_app.logger.warning("Integrity state changed outside this process; re-verifying")
        rt.apply(verify_installation(rt, repair=True))
        db.session.rollback()


@contextmanager
def audited_write():
    rt = get_runtime()
    if rt.lockdown_reason:
        raise IntegrityLockdown(rt.lockdown_reason)
    with rt.writer.hold():
        db.session.rollback()  # start from a fresh snapshot under the lock
        if audit.head_tuple() != rt.head or rt.store.signature() != rt.ckp_sig:
            rt.apply(verify_installation(rt, repair=True))
            db.session.rollback()
        if rt.lockdown_reason:
            raise IntegrityLockdown(rt.lockdown_reason)
        tx = Tx(rt)
        try:
            yield tx
            if not tx.events:
                raise RuntimeError("refusing an unaudited write")
            db.session.commit()
        except BaseException:
            db.session.rollback()
            raise
        try:
            for seq, event_mac in tx.events:
                entry = rt.store.append(rt.ckp_head_mac, rt.ckp_n + 1, seq, event_mac)
                rt.ckp_n, rt.ckp_head_mac = entry.n, entry.ckp_mac
            signature = rt.store.signature()
        except OSError:
            current_app.logger.exception("Checkpoint append failed; entering integrity lockdown")
            rt.lockdown_reason = "checkpoint write failed (recoverable at restart)"
            raise CheckpointPersistenceError(rt.lockdown_reason)
        rt.head = tx.events[-1]
        rt.ckp_sig = signature
        rt.expected.update(tx.state_updates)
        rt.record_links.update(tx.record_links)


@contextmanager
def maintenance_write():
    rt = get_runtime()
    if rt.lockdown_reason:
        raise IntegrityLockdown(rt.lockdown_reason)
    with rt.writer.hold():
        db.session.rollback()
        try:
            yield
            db.session.commit()
        except BaseException:
            db.session.rollback()
            raise


def report_integrity_failure(target_type: str, public_id: str, code: str, actor: str | None = None) -> None:
    """Record an object-level integrity failure once per process (fail closed by caller)."""
    rt = get_runtime()
    key = (target_type, public_id, code)
    current_app.logger.warning("Integrity failure: %s %s (%s)", target_type, public_id, code)
    if key in rt.reported:
        return
    rt.reported.add(key)
    if rt.lockdown_reason:
        return
    try:
        with audited_write() as tx:
            tx.audit(
                action="INTEGRITY_FAILURE",
                outcome="failure",
                actor_public_id=actor,
                target_type=target_type,
                target_public_id=public_id,
                details={"code": code},
            )
    except IntegrityLockdown:
        pass
