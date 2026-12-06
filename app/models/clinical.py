"""Clinical current rows and immutable authenticated record versions."""
from sqlalchemy import CheckConstraint, UniqueConstraint
from . import db

ENTRY_TYPES = ('vital', 'medication', 'allergy', 'problem', 'encounter', 'note')


class Patient(db.Model):
    __tablename__ = 'patients'
    id = db.Column(db.Integer, primary_key=True)
    public_id = db.Column(db.String(36), nullable=False, unique=True)
    owner_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='RESTRICT'), nullable=False, index=True)
    full_name = db.Column(db.String(120), nullable=False)
    date_of_birth = db.Column(db.String(10), nullable=False)
    provenance = db.Column(db.String(32), nullable=False, default='user')
    is_deleted = db.Column(db.Boolean, nullable=False, default=False)
    current_version_no = db.Column(db.Integer, nullable=False)


class ClinicalEntry(db.Model):
    """One typed clinical entry. Only the columns of its ``entry_type`` may be non-null;
    the field registry (services/entry_types.py) is the authoritative allowlist and every
    column below is covered by the signed version payload."""
    __tablename__ = 'clinical_entries'
    id = db.Column(db.Integer, primary_key=True)
    public_id = db.Column(db.String(36), nullable=False, unique=True)
    patient_id = db.Column(db.Integer, db.ForeignKey('patients.id', ondelete='RESTRICT'), nullable=False, index=True)
    entry_type = db.Column(db.String(16), nullable=False)
    effective_date = db.Column(db.String(10), nullable=False)
    provenance = db.Column(db.String(32), nullable=False, default='user')
    is_deleted = db.Column(db.Boolean, nullable=False, default=False)
    current_version_no = db.Column(db.Integer, nullable=False)
    # vital
    systolic_bp = db.Column(db.Integer)
    diastolic_bp = db.Column(db.Integer)
    heart_rate = db.Column(db.Integer)
    temperature_c = db.Column(db.String(5))
    weight_kg = db.Column(db.String(6))
    height_cm = db.Column(db.String(6))
    oxygen_saturation = db.Column(db.Integer)
    # medication
    medication_name = db.Column(db.String(120))
    dosage = db.Column(db.String(60))
    frequency = db.Column(db.String(60))
    medication_status = db.Column(db.String(16))
    # allergy
    substance = db.Column(db.String(120))
    reaction = db.Column(db.String(200))
    severity = db.Column(db.String(20))
    allergy_active = db.Column(db.Boolean)
    # problem (medical condition)
    condition_name = db.Column(db.String(160))
    condition_status = db.Column(db.String(16))
    condition_notes = db.Column(db.Text)
    # encounter
    encounter_reason = db.Column(db.String(200))
    observations = db.Column(db.Text)
    documentation = db.Column(db.Text)
    # note
    note_title = db.Column(db.String(160))
    note_body = db.Column(db.Text)

    __table_args__ = (
        CheckConstraint("entry_type IN ('vital','medication','allergy','problem','encounter','note')",
                        name='ck_clinical_entry_type'),
        CheckConstraint('current_version_no >= 1', name='ck_clinical_entry_version'),
    )


class PatientImage(db.Model):
    """A medical image. Image metadata (MIME type, size, dimensions, SHA-256, caption,
    provenance) lives only in the signed manifest versions in ``record_versions``; this row
    holds the identity, patient binding, storage name and tombstone state, all of which must
    equal the latest signed manifest."""
    __tablename__ = 'patient_images'
    id = db.Column(db.Integer, primary_key=True)
    public_id = db.Column(db.String(36), nullable=False, unique=True)
    patient_id = db.Column(db.Integer, db.ForeignKey('patients.id', ondelete='RESTRICT'), nullable=False, index=True)
    stored_name = db.Column(db.String(40), nullable=False, unique=True)
    is_deleted = db.Column(db.Boolean, nullable=False, default=False)
    current_version_no = db.Column(db.Integer, nullable=False)
    __table_args__ = (CheckConstraint('current_version_no >= 1', name='ck_patient_image_version'),)


class RecordVersion(db.Model):
    __tablename__ = 'record_versions'
    id = db.Column(db.Integer, primary_key=True)
    record_type = db.Column(db.String(20), nullable=False)
    record_public_id = db.Column(db.String(36), nullable=False)
    version_no = db.Column(db.Integer, nullable=False)
    payload = db.Column(db.Text, nullable=False)
    mac = db.Column(db.String(64), nullable=False)
    key_id = db.Column(db.String(16), nullable=False)
    prev_mac = db.Column(db.String(64), nullable=False)
    created_at = db.Column(db.String(27), nullable=False)
    __table_args__ = (UniqueConstraint('record_type', 'record_public_id', 'version_no'),)


class AIDraft(db.Model):
    """A physician-reviewed AI documentation draft. Content, ownership, sources, provider and
    status are signed versions in ``record_versions`` (record_type ``ai_draft``); this row's
    status and expiry must equal the latest signed version. A draft is never a clinical record:
    approval creates an ordinary signed clinical note through records.py."""
    __tablename__ = 'ai_drafts'
    id = db.Column(db.Integer, primary_key=True)
    public_id = db.Column(db.String(36), nullable=False, unique=True)
    patient_id = db.Column(db.Integer, db.ForeignKey('patients.id', ondelete='RESTRICT'), nullable=False, index=True)
    status = db.Column(db.String(16), nullable=False)
    expires_at = db.Column(db.String(27), nullable=False)
    current_version_no = db.Column(db.Integer, nullable=False)
    __table_args__ = (
        CheckConstraint("status IN ('pending','approved','rejected')", name='ck_ai_draft_status'),
        CheckConstraint('current_version_no >= 1', name='ck_ai_draft_version'),
    )


class AIBudget(db.Model):
    """Unsigned operational counters for external inference (one row per UTC day).
    Written only by services/ai/budget.py through maintenance_write with conditional updates."""
    __tablename__ = 'ai_budget'
    day = db.Column(db.String(10), primary_key=True)
    requests = db.Column(db.Integer, nullable=False, default=0)
    reserved_micro_usd = db.Column(db.Integer, nullable=False, default=0)
    spent_micro_usd = db.Column(db.Integer, nullable=False, default=0)
    __table_args__ = (
        CheckConstraint('requests >= 0 AND reserved_micro_usd >= 0 AND spent_micro_usd >= 0', name='ck_ai_budget'),
    )
