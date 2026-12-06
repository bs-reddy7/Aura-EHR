from __future__ import annotations

from sqlalchemy import CheckConstraint, Index

from . import db

AUDIT_OUTCOMES = ("success", "failure", "denied", "info")


class InstallationMeta(db.Model):
    """Single immutable row binding the database to its keys and checkpoint file."""

    __tablename__ = "installation_meta"
    __table_args__ = (CheckConstraint("id = 1", name="ck_meta_single_row"),)

    id = db.Column(db.Integer, primary_key=True)
    install_id = db.Column(db.String(36), nullable=False, unique=True)
    schema_version = db.Column(db.Integer, nullable=False)
    created_at = db.Column(db.String(27), nullable=False)
    fpr_session = db.Column(db.String(16), nullable=False)
    fpr_record = db.Column(db.String(16), nullable=False)
    fpr_audit = db.Column(db.String(16), nullable=False)
    fpr_checkpoint = db.Column(db.String(16), nullable=False)
    row_mac = db.Column(db.String(64), nullable=False)


class AuditEvent(db.Model):
    """Append-only, hash-chained, HMAC-authenticated audit event.

    ``version_no``/``version_mac_digest`` record the authenticated state of a target
    after a mutation; reconciliation uses them to detect replay and deletion.
    Patient/owner columns are used from Milestone 3.
    """

    __tablename__ = "audit_events"
    __table_args__ = (
        CheckConstraint("seq >= 1", name="ck_audit_seq_positive"),
        CheckConstraint(
            "outcome IN ('success','failure','denied','info')", name="ck_audit_outcome"
        ),
        Index("ix_audit_target", "target_type", "target_public_id", "seq"),
        Index("ix_audit_actor", "actor_public_id", "seq"),
    )

    seq = db.Column(db.Integer, primary_key=True, autoincrement=False)
    ts = db.Column(db.String(27), nullable=False)
    actor_public_id = db.Column(db.String(36))
    action = db.Column(db.String(48), nullable=False)
    outcome = db.Column(db.String(8), nullable=False)
    target_type = db.Column(db.String(24))
    target_public_id = db.Column(db.String(36))
    patient_public_id = db.Column(db.String(36))
    owner_public_id = db.Column(db.String(36))
    version_no = db.Column(db.Integer)
    version_mac_digest = db.Column(db.String(64))
    details = db.Column(db.Text, nullable=False, default="{}")
    prev_mac = db.Column(db.String(64), nullable=False)
    mac = db.Column(db.String(64), nullable=False, unique=True)
    key_id = db.Column(db.String(16), nullable=False)
