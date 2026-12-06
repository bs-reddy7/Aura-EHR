"""Longitudinal clinical views built only from a verified ``access.patient_overview`` snapshot.

No database access here: these are pure transformations, so nothing unverified can reach
them. Clinical history (what happened to the patient, and when) is kept separate from the
security audit history (Sentinel). Every item distinguishes the *clinical date* (the
entry's effective date) from the *record timestamps* (signed version creation times).
No values are invented, interpolated, interpreted or scored.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

from .entry_types import TYPES

PAGE_SIZE = 25
MAX_TREND_POINTS = 200

TIMELINE_KINDS = {
    'registration': 'Patient registration', 'vital': 'Vital signs', 'medication': 'Medication',
    'allergy': 'Allergy', 'problem': 'Medical condition', 'encounter': 'Encounter', 'note': 'Clinical note',
    'image': 'Medical image',
}
_DATE_RE = re.compile(r'^\d{4}-\d{2}-\d{2}$')


@dataclass
class DateRange:
    start: str | None = None
    end: str | None = None
    errors: list = field(default_factory=list)

    def contains(self, day: str) -> bool:
        return (self.start is None or day >= self.start) and (self.end is None or day <= self.end)


def parse_range(start: str | None, end: str | None) -> DateRange:
    """Validate optional ISO dates from query parameters. Invalid values are ignored with a
    message; nothing is guessed."""
    rng = DateRange()
    for name, value in (('start', start), ('end', end)):
        value = (value or '').strip()
        if not value:
            continue
        try:
            if not _DATE_RE.fullmatch(value):
                raise ValueError
            setattr(rng, name, date.fromisoformat(value).isoformat())
        except ValueError:
            rng.errors.append(f'Ignored the invalid {"start" if name == "start" else "end"} date.')
    if rng.start and rng.end and rng.start > rng.end:
        rng.errors.append('The start date is after the end date; the date filter was ignored.')
        rng.start = rng.end = None
    return rng


@dataclass
class TimelineItem:
    kind: str
    kind_label: str
    day: str                 # date used for ordering
    date_kind: str           # 'clinical' (occurrence) or 'record' (registration / upload time)
    title: str
    rows: list
    recorded_at: str
    modified_at: str | None
    public_id: str


def timeline(overview, *, kinds: set[str] | None = None, rng: DateRange | None = None, page: int = 1):
    """Returns ``(items_for_page, total, has_next)``, newest first."""
    rng = rng or DateRange()
    wanted = set(kinds or TIMELINE_KINDS) & set(TIMELINE_KINDS)
    items: list[TimelineItem] = []
    if 'registration' in wanted:
        items.append(TimelineItem('registration', TIMELINE_KINDS['registration'], overview.registered_at[:10],
                                  'record', 'Patient record created', [], overview.registered_at,
                                  overview.updated_at, overview.patient.public_id))
    for entry in overview.entries:
        if entry.entry_type in wanted:
            items.append(TimelineItem(entry.entry_type, TIMELINE_KINDS[entry.entry_type], entry.effective_date,
                                      'clinical', entry.title, entry.rows[1:], entry.recorded_at,
                                      entry.modified_at, entry.public_id))
    if 'image' in wanted:
        for image in overview.images:
            items.append(TimelineItem('image', TIMELINE_KINDS['image'], image.recorded_at[:10], 'record',
                                      image.caption or 'Medical image', [], image.recorded_at,
                                      image.modified_at, image.public_id))
    items = [i for i in items if rng.contains(i.day)]
    items.sort(key=lambda i: (i.day, i.recorded_at), reverse=True)
    page = max(page, 1)
    start = (page - 1) * PAGE_SIZE
    return items[start:start + PAGE_SIZE], len(items), len(items) > start + PAGE_SIZE


# --------------------------------------------------------------------------- vital trends

METRICS = [
    # chart key, title, unit, [(field, series label)]
    ('blood_pressure', 'Blood pressure', 'mmHg', [('systolic_bp', 'Systolic'), ('diastolic_bp', 'Diastolic')]),
    ('heart_rate', 'Heart rate', 'bpm', [('heart_rate', 'Heart rate')]),
    ('temperature', 'Temperature', '°C', [('temperature_c', 'Temperature')]),
    ('weight', 'Weight', 'kg', [('weight_kg', 'Weight')]),
    ('height', 'Height', 'cm', [('height_cm', 'Height')]),
    ('oxygen_saturation', 'Oxygen saturation', '%', [('oxygen_saturation', 'SpO₂')]),
]
assert {f for _k, _t, _u, fields in METRICS for f, _l in fields} == {f.name for f in TYPES['vital'].fields}


def _number(value):
    """Stored integers stay integers; one-decimal strings become floats for the chart only.
    Missing stays None (rendered as a gap, never as zero)."""
    if value is None:
        return None
    return float(value) if isinstance(value, str) else value


def vital_trends(overview, rng: DateRange | None = None):
    """Chart specifications and an accessible table from verified vital-sign entries.

    Returns ``(charts, table, truncated)``. Each chart: ``key``, ``title``, ``unit``,
    ``count`` (measurements present) and ``spec`` = {labels, unit, series[{label, values}]}
    for static/js/charts.js. Points are in chronological order; dates with no value for a
    series are null. At most MAX_TREND_POINTS most recent measurements are used.
    """
    rng = rng or DateRange()
    vitals = sorted((e for e in overview.entries if e.entry_type == 'vital' and rng.contains(e.effective_date)),
                    key=lambda e: (e.effective_date, e.recorded_at))
    truncated = len(vitals) > MAX_TREND_POINTS
    vitals = vitals[-MAX_TREND_POINTS:]
    labels = [v.effective_date for v in vitals]
    charts = []
    for key, title, unit, fields in METRICS:
        series = [{'label': f'{label} ({unit})', 'values': [_number(v.fields.get(name)) for v in vitals]}
                  for name, label in fields]
        count = sum(1 for s in series for value in s['values'] if value is not None)
        charts.append({'key': key, 'title': title, 'unit': unit, 'count': count,
                       'spec': {'labels': labels, 'unit': unit, 'series': series}})
    table = [{'date': v.effective_date, 'public_id': v.public_id,
              'values': {name: v.display[name] for _k, _t, _u, fields in METRICS for name, _l in fields}}
             for v in reversed(vitals)]
    return charts, table, truncated
