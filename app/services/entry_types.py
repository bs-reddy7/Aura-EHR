"""Typed clinical-entry registry: the single field allowlist, validator and display
formatter for all six entry types.

Every create/update goes through ``validate_entry``: unknown fields are rejected, every
known field of the type is parsed server-side, and the result is a plain typed dict whose
keys are exactly the type's columns. Generic CRUD, signing and rendering iterate this
registry; nothing else decides which columns belong to an entry type.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation

MIN_DATE = date(1900, 1, 1)


class EntryValidationError(ValueError):
    def __init__(self, errors: dict[str, str]):
        super().__init__('; '.join(f'{k}: {v}' for k, v in errors.items()))
        self.errors = errors


@dataclass(frozen=True)
class Field:
    name: str
    label: str
    kind: str                      # text, textarea, int, decimal, choice, bool
    required: bool = False
    max_len: int = 0
    min_value: int | str | None = None
    max_value: int | str | None = None
    choices: tuple[tuple[str, str], ...] = ()
    places: int = 1                # decimals for kind == 'decimal'
    unit: str = ''


@dataclass(frozen=True)
class EntryType:
    key: str
    slug: str
    label: str                     # section title
    singular: str
    date_label: str
    date_widget: str               # 'native' (input type=date) or 'flatpickr'
    fields: tuple[Field, ...]
    title_field: str | None        # field used as the row title (None: synthesized)


MEDICATION_STATUS = (('active', 'Active'), ('paused', 'Paused'), ('stopped', 'Stopped'), ('completed', 'Completed'))
SEVERITY = (('mild', 'Mild'), ('moderate', 'Moderate'), ('severe', 'Severe'), ('life_threatening', 'Life-threatening'))
CONDITION_STATUS = (('active', 'Active'), ('chronic', 'Chronic'), ('in_remission', 'In remission'), ('resolved', 'Resolved'))

TYPES: dict[str, EntryType] = {t.key: t for t in (
    EntryType('vital', 'vitals', 'Vital signs', 'vital signs', 'Measured on', 'native', (
        Field('systolic_bp', 'Systolic BP', 'int', min_value=50, max_value=300, unit='mmHg'),
        Field('diastolic_bp', 'Diastolic BP', 'int', min_value=20, max_value=200, unit='mmHg'),
        Field('heart_rate', 'Heart rate', 'int', min_value=20, max_value=300, unit='bpm'),
        Field('temperature_c', 'Temperature', 'decimal', min_value='25.0', max_value='45.0', places=1, unit='°C'),
        Field('weight_kg', 'Weight', 'decimal', min_value='0.2', max_value='500.0', places=1, unit='kg'),
        Field('height_cm', 'Height', 'decimal', min_value='20.0', max_value='275.0', places=1, unit='cm'),
        Field('oxygen_saturation', 'Oxygen saturation', 'int', min_value=50, max_value=100, unit='%'),
    ), None),
    EntryType('medication', 'medications', 'Medications', 'medication', 'Start date', 'native', (
        Field('medication_name', 'Medication name', 'text', required=True, max_len=120),
        Field('dosage', 'Dosage', 'text', required=True, max_len=60),
        Field('frequency', 'Frequency', 'text', required=True, max_len=60),
        Field('medication_status', 'Status', 'choice', required=True, choices=MEDICATION_STATUS),
    ), 'medication_name'),
    EntryType('allergy', 'allergies', 'Allergies', 'allergy', 'Recorded on', 'native', (
        Field('substance', 'Substance', 'text', required=True, max_len=120),
        Field('reaction', 'Reaction', 'text', required=True, max_len=200),
        Field('severity', 'Severity', 'choice', required=True, choices=SEVERITY),
        Field('allergy_active', 'Allergy is active', 'bool'),
    ), 'substance'),
    EntryType('problem', 'conditions', 'Medical conditions', 'medical condition', 'Diagnosis date', 'native', (
        Field('condition_name', 'Condition name', 'text', required=True, max_len=160),
        Field('condition_status', 'Status', 'choice', required=True, choices=CONDITION_STATUS),
        Field('condition_notes', 'Notes', 'textarea', max_len=2000),
    ), 'condition_name'),
    EntryType('encounter', 'encounters', 'Encounters', 'encounter', 'Encounter date', 'flatpickr', (
        Field('encounter_reason', 'Reason for encounter', 'text', required=True, max_len=200),
        Field('observations', 'Observations', 'textarea', max_len=4000),
        Field('documentation', 'Documentation', 'textarea', required=True, max_len=8000),
    ), 'encounter_reason'),
    EntryType('note', 'notes', 'Clinical notes', 'clinical note', 'Note date', 'native', (
        Field('note_title', 'Title', 'text', required=True, max_len=160),
        Field('note_body', 'Clinical documentation', 'textarea', required=True, max_len=8000),
    ), 'note_title'),
)}

BY_SLUG = {t.slug: t for t in TYPES.values()}
ALL_FIELDS = tuple(f.name for t in TYPES.values() for f in t.fields)
_DECIMAL_RE = re.compile(r'^\d{1,3}(\.\d)?$')


def get_type(key_or_slug: str) -> EntryType | None:
    return TYPES.get(key_or_slug) or BY_SLUG.get(key_or_slug)


def _clean_text(value, field: Field) -> str | None:
    if value is None:
        value = ''
    if not isinstance(value, str):
        raise ValueError('Enter text.')
    multiline = field.kind == 'textarea'
    value = unicodedata.normalize('NFC', value.replace('\r\n', '\n').replace('\r', '\n')).strip()
    allowed = {'\n', '\t'} if multiline else set()
    if any((ord(c) < 32 and c not in allowed) or ord(c) == 127 for c in value):
        raise ValueError('Remove control characters.')
    if not value:
        if field.required:
            raise ValueError('This field is required.')
        return None
    if len(value) > field.max_len:
        raise ValueError(f'Use at most {field.max_len} characters.')
    return value


def _clean(field: Field, value):
    if field.kind in ('text', 'textarea'):
        return _clean_text(value, field)
    if field.kind == 'bool':
        if isinstance(value, bool):
            return value
        if value in (None, '', 'n', 'false', '0'):
            return False
        if value in ('y', 'true', '1', 'on'):
            return True
        raise ValueError('Invalid value.')
    if field.kind == 'choice':
        if value in (None, ''):
            if field.required:
                raise ValueError('Select an option.')
            return None
        if value not in dict(field.choices):
            raise ValueError('Select a valid option.')
        return value
    # numeric kinds: accept str (form input) or int; never floats
    if value is None or (isinstance(value, str) and not value.strip()):
        if field.required:
            raise ValueError('This field is required.')
        return None
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise ValueError('Enter a number.')
    text = str(value).strip()
    if field.kind == 'int':
        if not re.fullmatch(r'\d{1,3}', text):
            raise ValueError('Enter a whole number.')
        number = int(text)
        if not field.min_value <= number <= field.max_value:
            raise ValueError(f'Enter a value between {field.min_value} and {field.max_value} {field.unit}.'.strip())
        return number
    if not _DECIMAL_RE.fullmatch(text):
        raise ValueError('Enter a number with at most one decimal place.')
    try:
        number = Decimal(text)
    except InvalidOperation:  # pragma: no cover - regex guarantees a decimal
        raise ValueError('Enter a number.') from None
    if not Decimal(field.min_value) <= number <= Decimal(field.max_value):
        raise ValueError(f'Enter a value between {field.min_value} and {field.max_value} {field.unit}.'.strip())
    return f'{number:.{field.places}f}'


def parse_date(value, *, not_before: str | None = None) -> str:
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value.strip()):
        raise ValueError('Enter a valid date (YYYY-MM-DD).')
    try:
        parsed = date.fromisoformat(value.strip())
    except ValueError:
        raise ValueError('Enter a valid date (YYYY-MM-DD).') from None
    if parsed < MIN_DATE:
        raise ValueError('Enter a date after 1900.')
    if parsed > date.today():
        raise ValueError('The date cannot be in the future.')
    if not_before and parsed.isoformat() < not_before:
        raise ValueError("The date cannot be before the patient's date of birth.")
    return parsed.isoformat()


def validate_entry(entry_type: str, effective_date, values: dict, *, not_before: str | None = None) -> tuple[str, dict]:
    """Return ``(effective_date, typed values)``. Raises EntryValidationError."""
    spec = TYPES.get(entry_type)
    if spec is None:
        raise EntryValidationError({'entry_type': 'Unknown entry type.'})
    if not isinstance(values, dict):
        raise EntryValidationError({'__all__': 'Invalid input.'})
    allowed = {f.name for f in spec.fields}
    unknown = set(values) - allowed
    if unknown:
        raise EntryValidationError({'__all__': 'Unexpected fields: ' + ', '.join(sorted(unknown))})
    errors: dict[str, str] = {}
    clean: dict = {}
    try:
        day = parse_date(effective_date, not_before=not_before)
    except ValueError as exc:
        errors['effective_date'] = str(exc)
        day = None
    for field in spec.fields:
        try:
            clean[field.name] = _clean(field, values.get(field.name))
        except ValueError as exc:
            errors[field.name] = str(exc)
    if entry_type == 'vital' and not errors:
        if all(clean[f.name] is None for f in spec.fields):
            errors['__all__'] = 'Record at least one measurement.'
        sys_bp, dia_bp = clean['systolic_bp'], clean['diastolic_bp']
        if (sys_bp is None) != (dia_bp is None):
            errors['diastolic_bp' if dia_bp is None else 'systolic_bp'] = 'Enter both systolic and diastolic pressure.'
        elif sys_bp is not None and sys_bp <= dia_bp:
            errors['systolic_bp'] = 'Systolic pressure must be higher than diastolic pressure.'
    if errors:
        raise EntryValidationError(errors)
    return day, clean


def empty_values() -> dict:
    return dict.fromkeys(ALL_FIELDS)


def display_value(field: Field, value) -> str:
    if value is None:
        return '—'
    if field.kind == 'bool':
        return 'Yes' if value else 'No'
    if field.kind == 'choice':
        return dict(field.choices).get(value, value)
    if field.unit:
        return f'{value} {field.unit}'
    return str(value)


def display_rows(entry_type: str, data: dict) -> list[tuple[str, str]]:
    """(label, text) pairs for rendering; values are plain strings (escaped by Jinja)."""
    spec = TYPES[entry_type]
    rows = [(spec.date_label, data.get('effective_date') or '—')]
    if entry_type == 'vital' and data.get('systolic_bp') is not None:
        rows.append(('Blood pressure', f"{data['systolic_bp']}/{data['diastolic_bp']} mmHg"))
    for field in spec.fields:
        if field.name in ('systolic_bp', 'diastolic_bp'):
            continue
        rows.append((field.label, display_value(field, data.get(field.name))))
    return rows


def entry_title(entry_type: str, data: dict) -> str:
    spec = TYPES[entry_type]
    if spec.title_field:
        return data.get(spec.title_field) or spec.singular
    parts = []
    if data.get('systolic_bp') is not None:
        parts.append(f"BP {data['systolic_bp']}/{data['diastolic_bp']}")
    if data.get('heart_rate') is not None:
        parts.append(f"HR {data['heart_rate']}")
    if data.get('oxygen_saturation') is not None:
        parts.append(f"SpO₂ {data['oxygen_saturation']}%")
    if data.get('temperature_c') is not None:
        parts.append(f"{data['temperature_c']} °C")
    return ' · '.join(parts) or 'Vital signs'
