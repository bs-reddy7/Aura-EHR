"""Deterministic record-completeness checks (no LLM, no AI dependency). Documentation-quality hints only:
not clinical decision support and not treatment recommendations."""
from __future__ import annotations

from datetime import date, timedelta


def completeness_checks(entries_by_type: dict, *, withheld: int, today: date | None = None) -> list[dict]:
    """``entries_by_type`` maps entry type -> verified, non-deleted entry copies."""
    today = today or date.today()
    out = []

    def add(code, message):
        out.append({'code': code, 'message': message})

    if withheld:
        add('record_incomplete', f'{withheld} record(s) were withheld by integrity verification; '
                                 'the available record may be incomplete.')
    if not entries_by_type.get('allergy'):
        add('no_allergy_documentation', 'No allergy documentation is recorded (neither allergies nor their absence).')
    vitals = sorted(entries_by_type.get('vital', []), key=lambda e: e.effective_date, reverse=True)
    if not vitals:
        add('no_vitals', 'No vital signs are recorded.')
    elif date.fromisoformat(vitals[0].effective_date) < today - timedelta(days=365):
        add('no_recent_vitals', f'The most recent vital signs are from {vitals[0].effective_date} (over 12 months ago).')
    if vitals and not any(v.fields.get('systolic_bp') is not None for v in vitals):
        add('no_blood_pressure', 'No blood pressure measurement is recorded.')
    meds = entries_by_type.get('medication', [])
    if not meds:
        add('no_medications', 'No medications are recorded (neither current medications nor their absence).')
    active = {}
    for med in meds:
        if med.fields.get('medication_status') == 'active':
            key = (med.fields.get('medication_name') or '').strip().casefold()
            active.setdefault(key, []).append(med)
    for entries in active.values():
        if len(entries) > 1:
            add('duplicate_active_medication',
                f"{entries[0].fields.get('medication_name')} is recorded as active {len(entries)} times.")
    for enc in entries_by_type.get('encounter', []):
        if not enc.fields.get('observations'):
            add('encounter_without_observations', f'The encounter on {enc.effective_date} has no observations recorded.')
    return out
