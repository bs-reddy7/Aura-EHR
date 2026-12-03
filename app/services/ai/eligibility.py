"""External-inference eligibility: deterministic, application-enforced (never an LLM decision).

A verified record may leave the machine only if ALL of the following hold:
  1. the in-code curated dataset still hashes to the pinned DATASET_SHA256;
  2. every signed version of the record carries the curated marker {dataset, item}, which only
     the operator seeding CLI can add (it is ignored inside HTTP requests) and which is covered
     by the record-key MAC, so it cannot be added or moved by editing the database;
  3. the latest signed content (patient: name + birth date; entry: type, date, fields, deletion
     state) hashes to exactly the pinned dataset item named by the marker;
  4. the signed provenance is ``curated-demo-v1``.
Any browser edit creates a version without the marker and resets provenance to ``user``, so an
edited curated record is never eligible again. User-created patients, user-authored entries,
AI-assisted notes and images are never eligible.
"""
from __future__ import annotations

from functools import lru_cache

from ..demo_seed import DATASET_SHA256, PATIENTS, dataset_digest
from ..entry_types import validate_entry
from ..integrity import canonical, sha256_hex
from ..records import DEMO_PROVENANCE


def patient_content(data: dict) -> dict:
    return {'full_name': data['full_name'], 'date_of_birth': data['date_of_birth']}


def entry_content(data: dict) -> dict:
    return {'entry_type': data['entry_type'], 'effective_date': data['effective_date'],
            'fields': data['fields'], 'is_deleted': data['is_deleted']}


def _digest(content: dict) -> str:
    return sha256_hex(canonical(content))


@lru_cache(maxsize=1)
def curated_items() -> dict | None:
    """item -> content digest of the pinned dataset's final state, or None if unpinned."""
    if dataset_digest() != DATASET_SHA256:
        return None
    items = {}
    try:
        for i, patient in enumerate(PATIENTS):
            items[f'p{i}'] = _digest(patient_content(patient))
            for j, (entry_type, day, values) in enumerate(patient['entries']):
                final, deleted = dict(values), False
                for index, change in patient['updates']:
                    if index == j:
                        if change == 'delete':
                            deleted = True
                        else:
                            final = {**final, **change}
                clean_day, fields = validate_entry(entry_type, day, final)
                items[f'p{i}.e{j}'] = _digest({'entry_type': entry_type, 'effective_date': clean_day,
                                               'fields': fields, 'is_deleted': deleted})
    except ValueError:  # pragma: no cover - the pinned dataset validates
        return None
    return items


def record_eligibility(record_type: str, payloads: list[dict]) -> tuple[bool, str]:
    """``(eligible, reason)`` for one verified record given its verified signed payloads."""
    items = curated_items()
    if items is None:
        return False, 'dataset_not_pinned'
    if record_type not in ('patient', 'clinical_entry'):
        return False, 'not_curated'
    latest = payloads[-1]
    marker = latest.get('curated')
    if not isinstance(marker, dict) or marker.get('dataset') != DATASET_SHA256:
        return False, 'not_curated'
    if any(not isinstance(p.get('curated'), dict) or p['curated'] != marker for p in payloads):
        return False, 'user_modified'
    data = latest['data']
    if data.get('provenance') != DEMO_PROVENANCE:
        return False, 'not_curated'
    item = marker.get('item', '')
    expected = items.get(item)
    is_entry_item = '.' in item
    if expected is None or is_entry_item != (record_type == 'clinical_entry'):
        return False, 'unknown_item'
    content = entry_content(data) if record_type == 'clinical_entry' else patient_content(data)
    if _digest(content) != expected:
        return False, 'content_differs_from_curated_dataset'
    return True, 'eligible'
