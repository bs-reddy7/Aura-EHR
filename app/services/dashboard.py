"""Physician dashboard built only from verified, doctor-scoped data.

Counts and integrity status come from ``access.verify_doctor_records`` (the same live
verification Sentinel uses). Recent registrations, recent clinical activity and documentation
completeness come from ``access.patient_overview`` snapshots of the doctor's most recent
active patients (bounded by MAX_PATIENTS). This module does not import AURA Intelligence, so
the dashboard keeps working when Intelligence is removed.
"""
from __future__ import annotations

from types import SimpleNamespace

from . import access
from .quality import completeness_checks

MAX_PATIENTS = 50
RECENT = 8


def build(owner_public_id: str):
    report = access.verify_doctor_records(owner_public_id)
    overviews = []
    for public_id in access.owned_patient_ids(owner_public_id, MAX_PATIENTS + 1):
        overview = access.patient_overview(owner_public_id, public_id)
        if overview is not None:
            overviews.append(overview)
    sampled_all = len(overviews) <= MAX_PATIENTS
    overviews = overviews[:MAX_PATIENTS]

    registrations = sorted(({'patient': o.patient, 'at': o.registered_at} for o in overviews),
                           key=lambda r: r['at'], reverse=True)[:RECENT]
    activity = []
    for o in overviews:
        for entry in o.entries:
            activity.append({'patient': o.patient, 'kind': entry.spec.singular, 'title': entry.title,
                             'at': entry.modified_at or entry.recorded_at, 'updated': entry.modified_at is not None,
                             'entry_id': entry.public_id, 'image_id': None})
        for image in o.images:
            activity.append({'patient': o.patient, 'kind': 'medical image', 'title': image.caption or 'Medical image',
                             'at': image.modified_at or image.recorded_at, 'updated': image.modified_at is not None,
                             'entry_id': None, 'image_id': image.public_id})
    activity.sort(key=lambda a: a['at'], reverse=True)

    gaps = []
    for o in overviews:
        by_type = {}
        for entry in o.entries:
            by_type.setdefault(entry.entry_type, []).append(entry)
        checks = completeness_checks(by_type, withheld=o.withheld)
        if checks:
            gaps.append({'patient': o.patient, 'checks': checks})

    counts = report.counts
    return SimpleNamespace(
        report=report,
        active_patients=counts['patient']['verified'],
        clinical_entries=counts['clinical_entry']['verified'],
        images=counts['patient_image']['verified'],
        withheld=sum(c['withheld'] + c['missing'] for c in counts.values()),
        registrations=registrations,
        activity=activity[:RECENT],
        gaps=gaps,
        sampled_all=sampled_all,
    )
