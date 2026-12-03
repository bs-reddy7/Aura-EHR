"""SQLAlchemy models (see docs/DATABASE.md).

Milestone 2 authentication tables and Milestone 3 clinical tables.
"""

from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()

from .audit import AuditEvent, InstallationMeta  # noqa: E402,F401
from .auth import AuthToken, User, UserSession  # noqa: E402,F401
from .clinical import ENTRY_TYPES, AIBudget, AIDraft, ClinicalEntry, Patient, PatientImage, RecordVersion  # noqa: E402,F401

# Append-only enforcement inside SQLite (defence in depth; the MAC chain is the real control).
APPEND_ONLY_TRIGGERS = [
    """CREATE TRIGGER IF NOT EXISTS record_versions_no_update BEFORE UPDATE ON record_versions
       BEGIN SELECT RAISE(ABORT, 'record_versions is append-only'); END""",
    """CREATE TRIGGER IF NOT EXISTS record_versions_no_delete BEFORE DELETE ON record_versions
       BEGIN SELECT RAISE(ABORT, 'record_versions is append-only'); END""",
    """CREATE TRIGGER IF NOT EXISTS audit_events_no_update BEFORE UPDATE ON audit_events
       BEGIN SELECT RAISE(ABORT, 'audit_events is append-only'); END""",
    """CREATE TRIGGER IF NOT EXISTS audit_events_no_delete BEFORE DELETE ON audit_events
       BEGIN SELECT RAISE(ABORT, 'audit_events is append-only'); END""",
    """CREATE TRIGGER IF NOT EXISTS installation_meta_no_update BEFORE UPDATE ON installation_meta
       BEGIN SELECT RAISE(ABORT, 'installation_meta is immutable'); END""",
    """CREATE TRIGGER IF NOT EXISTS installation_meta_no_delete BEFORE DELETE ON installation_meta
       BEGIN SELECT RAISE(ABORT, 'installation_meta is immutable'); END""",
]

SCHEMA_VERSION = 6
