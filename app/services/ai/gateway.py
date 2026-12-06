"""AI Security / Privacy Gateway: the only path from the application to an AI provider.

Order of enforcement for every request (all deterministic application code):
  1. authenticated, verified session for exactly this doctor (request context required);
  2. provider selected from server configuration (never from request data);
  3. task parameters validated (curated questions / structured draft selections);
     free text is refused for external providers;
  4. per-doctor rate limits;
  5. context built by the backend: owner-scoped SQL → patient and every entry verified
     (MAC chain + audited state) → withheld/missing records counted, never sent;
  6. external providers: patient AND each record must pass eligibility.py; ineligible
     records are excluded (and the exclusion disclosed); an ineligible patient is refused;
  7. minimization: no names, birth dates (age only), internal IDs (local aliases S1..Sn),
     images or other patients; bounded field and context sizes;
  8. external: circuit breaker and concurrency-safe budget reservation;
  9. provider call with timeout; output size limit; strict schema validation;
     every cited alias checked against this request's approved source set;
 10. an AI_REQUEST audit event (no clinical content) for every outcome.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date
from types import SimpleNamespace

from flask import current_app, g, has_request_context
from sqlalchemy import select

from ...models import ClinicalEntry, PatientImage, User, db
from ...security.ratelimit import RateLimited, limiter
from ..access import _entry_copy, _patient_copy, _report_all, owned_patient
from ..records import ENTRY, IMAGE, RecordIntegrityError, safe_public_id, verify_entry, verify_patient
from ..transactions import audited_write, refresh_if_changed
from ..verification import get_runtime
from . import budget, schemas
from .eligibility import record_eligibility
from .providers import (EXTERNAL_PROVIDERS, AIProvider, CircuitBreaker, ProviderError, ProviderRequest,
                        ProviderUnavailable, build_provider, provider_label)
from ..quality import completeness_checks

TYPE_ORDER = ('problem', 'medication', 'allergy', 'vital', 'encounter', 'note')
MAX_PER_TYPE = 10
MAX_FIELD_CHARS = 600
CURATED_QUESTIONS = {
    'allergies': 'What allergies are documented?',
    'medications': 'What medications are currently recorded?',
    'latest_bp': 'What was the latest recorded blood pressure?',
    'encounters': 'What encounters are available?',
    'conditions': 'Which medical conditions are documented?',
    'missing_fields': 'Which important fields are missing?',
}
DRAFT_KINDS = {'encounter_summary': 'Encounter summary (select an encounter)',
               'progress_note': 'Progress note from recorded conditions, medications and allergies'}
MAX_FREE_TEXT = 300


class AIRefused(Exception):
    """The request was refused or failed safely. ``message`` is safe to display."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class Source:
    alias: str
    record_type: str
    public_id: str
    version_no: int
    entry_type: str | None
    effective_date: str | None
    fields: dict
    title: str = ''


@dataclass
class PreparedContext:
    patient: SimpleNamespace
    patient_version: int
    age_years: int
    external: bool
    patient_eligible: bool
    patient_reason: str
    sources: list = field(default_factory=list)
    withheld: int = 0
    excluded_ineligible: int = 0
    images_excluded: int = 0
    truncated: bool = False
    checks: list = field(default_factory=list)
    verified_entries: dict = field(default_factory=dict)

    @property
    def complete(self) -> bool:
        return not (self.withheld or self.excluded_ineligible or self.truncated)


def _require_session(owner_public_id: str) -> None:
    if (not has_request_context() or g.get('user') is None or g.get('auth_session') is None
            or g.user.public_id != owner_public_id):
        raise AIRefused('unauthenticated', 'An authenticated session is required.')


def ai_state():
    return current_app.extensions.setdefault('aura_ai_breaker', CircuitBreaker())


def current_provider() -> AIProvider:
    return build_provider(current_app.config)


def provider_status() -> dict:
    try:
        provider = current_provider()
    except ProviderUnavailable as exc:
        name = current_app.config.get('AI_PROVIDER')
        return {'available': False, 'reason': str(exc), 'name': name, 'label': provider_label(name),
                'external': name in EXTERNAL_PROVIDERS, 'demo': False, 'model': ''}
    if provider.external and ai_state().open():
        return {'available': False, 'reason': 'The external provider failed repeatedly; paused for a few minutes.',
                'name': provider.name, 'label': provider.label, 'external': True, 'demo': False,
                'model': provider.model}
    return {'available': True, 'reason': '', 'name': provider.name, 'label': provider.label,
            'external': provider.external, 'demo': provider.demo, 'model': provider.model}


def _age(dob: str) -> int:
    born, today = date.fromisoformat(dob), date.today()
    return today.year - born.year - ((today.month, today.day) < (born.month, born.day))


def prepare(owner_public_id: str, patient_public_id: str, *, external: bool) -> PreparedContext | None:
    """Verified, owner-scoped, minimized context. None if the patient is not accessible."""
    rt = get_runtime()
    failures = []
    with rt.writer.hold():
        db.session.rollback()
        refresh_if_changed(rt)
        owner = db.session.execute(select(User).where(User.public_id == owner_public_id)).scalar_one()
        try:
            patient = owned_patient(owner_public_id, patient_public_id, report=False)
            payloads = verify_patient(patient, owner, rt.expected, rt.keys) if patient is not None else None
        except RecordIntegrityError:
            failures.append(('patient', safe_public_id(patient_public_id) or 'invalid', 'verification_failed'))
            patient = None
        if patient is None:
            db.session.rollback()
            _report_all(failures, owner_public_id)
            return None
        eligible, reason = record_eligibility('patient', payloads)
        ctx = PreparedContext(patient=_patient_copy(patient), patient_version=patient.current_version_no,
                              age_years=_age(patient.date_of_birth), external=external,
                              patient_eligible=eligible, patient_reason=reason)
        present, by_type = set(), {t: [] for t in TYPE_ORDER}
        for entry in db.session.execute(select(ClinicalEntry).where(ClinicalEntry.patient_id == patient.id)).scalars():
            present.add(entry.public_id)
            try:
                entry_payloads = verify_entry(entry, patient, owner, rt.expected, rt.keys)
            except RecordIntegrityError:
                failures.append((ENTRY, entry.public_id, 'verification_failed'))
                continue
            if entry.is_deleted:
                continue
            copy = _entry_copy(entry)
            ok, _why = record_eligibility(ENTRY, entry_payloads)
            by_type[entry.entry_type].append((copy, ok))
        missing = [key for key, (parent, _o) in rt.record_links.items()
                   if key[0] in (ENTRY, IMAGE) and parent == patient.public_id and key[1] not in present]
        images = db.session.execute(select(PatientImage.public_id).where(PatientImage.patient_id == patient.id)).all()
        present |= {row[0] for row in images}
        missing = [k for k in missing if k[1] not in present]
        failures.extend((kind, rid, 'missing_row') for kind, rid in missing)
        ctx.withheld = len(failures)
        ctx.images_excluded = len(images)
        db.session.rollback()
    _report_all(failures, owner_public_id)

    included = {t: [] for t in TYPE_ORDER}
    for entry_type in TYPE_ORDER:
        rows = sorted(by_type[entry_type], key=lambda pair: pair[0].effective_date, reverse=True)
        for copy, ok in rows:
            if external and not ok:
                ctx.excluded_ineligible += 1
                continue
            included[entry_type].append(copy)
    ctx.verified_entries = included
    ctx.checks = completeness_checks(included, withheld=ctx.withheld + ctx.excluded_ineligible)
    n = 0
    for entry_type in TYPE_ORDER:
        rows = included[entry_type]
        if len(rows) > MAX_PER_TYPE:
            ctx.truncated = True
        for copy in rows[:MAX_PER_TYPE]:
            n += 1
            ctx.sources.append(Source(alias=f'S{n}', record_type=ENTRY, public_id=copy.public_id,
                                      version_no=copy.current_version_no, entry_type=entry_type,
                                      effective_date=copy.effective_date, fields=dict(copy.fields), title=copy.title))
    return ctx


def build_payload(ctx: PreparedContext, task: str, extra: dict | None = None) -> dict:
    """The exact JSON object the provider receives. Contains no names, birth dates,
    application IDs, image data or other patients' data."""
    def clip(value):
        return value[:MAX_FIELD_CHARS] if isinstance(value, str) else value

    payload = {
        'task': task,
        'patient': {'age_years': ctx.age_years, 'record_complete': ctx.complete},
        'sources': [{'ref': s.alias, 'type': s.entry_type, 'date': s.effective_date,
                     'fields': {k: clip(v) for k, v in s.fields.items() if v is not None}} for s in ctx.sources],
        'known_gaps': [c['message'] for c in ctx.checks],
        **(extra or {}),
    }
    limit = int(current_app.config['AI_MAX_CONTEXT_CHARS'])
    while len(json.dumps(payload, ensure_ascii=False)) > limit and payload['sources']:
        dropped = payload['sources'].pop()
        ctx.sources = [s for s in ctx.sources if s.alias != dropped['ref']]
        ctx.truncated = True
        payload['patient']['record_complete'] = False
    if len(json.dumps(payload, ensure_ascii=False)) > limit:
        raise AIRefused('context_too_large', 'The request context is too large.')
    return payload


def _audit(owner_public_id, patient_public_id, task, provider, outcome, **details):
    with audited_write() as tx:
        tx.audit(action='AI_REQUEST', outcome=outcome, actor_public_id=owner_public_id, target_type='patient',
                 target_public_id=patient_public_id, patient_public_id=patient_public_id,
                 details={'task': task, 'provider': provider.name if provider else 'none',
                          'external': bool(provider and provider.external), **details})


def _resolve_citations(items: list, allowed: dict, *, gaps_section: str | None = 'gaps') -> list:
    out = []
    for item in items:
        aliases = item.get('sources', [])
        resolved = [allowed[a] for a in aliases if a in allowed]
        unsupported = [a for a in aliases if a not in allowed]
        section = item.get('section')
        out.append(SimpleNamespace(section=section, heading=item.get('heading'), text=item.get('text', ''),
                                   sources=resolved, unsupported=unsupported,
                                   no_source=not resolved and section != gaps_section))
    return out


def run(task: str, owner_public_id: str, patient_public_id: str, params: dict | None = None):
    """Execute one AI task. Returns a result namespace, None (404) or raises AIRefused /
    RateLimited / ProviderUnavailable."""
    params = params or {}
    _require_session(owner_public_id)
    try:
        provider = current_provider()
    except ProviderUnavailable as exc:
        raise AIRefused('provider_unavailable', str(exc)) from None
    extra: dict = {}
    if task == 'qa':
        key = params.get('question', '')
        free = (params.get('free_text') or '').strip()
        if key == 'free_text':
            if provider.external:
                raise AIRefused('free_text_not_allowed', 'Free-text questions are never sent to the external '
                                                         'provider. Choose a curated question.')
            if not 1 <= len(free) <= MAX_FREE_TEXT or any(ord(c) < 32 for c in free):
                raise AIRefused('invalid_question', f'Enter a question of up to {MAX_FREE_TEXT} characters.')
            extra = {'question': 'free_text', 'question_text': free}
        elif key in CURATED_QUESTIONS:
            extra = {'question': key, 'question_text': CURATED_QUESTIONS[key]}
        else:
            raise AIRefused('invalid_question', 'Choose one of the listed questions.')
    elif task == 'draft':
        if params.get('kind') not in DRAFT_KINDS:
            raise AIRefused('invalid_selection', 'Choose a draft type.')
    elif task != 'briefing':
        raise AIRefused('invalid_task', 'Unsupported request.')

    if not (limiter().hit('ai_user_minute', owner_public_id) and limiter().hit('ai_user_day', owner_public_id)):
        raise RateLimited()

    ctx = prepare(owner_public_id, patient_public_id, external=provider.external)
    if ctx is None:
        return None
    patient_id = ctx.patient.public_id
    if provider.external and not ctx.patient_eligible:
        _audit(owner_public_id, patient_id, task, provider, 'denied', code='not_eligible')
        raise AIRefused('not_eligible', 'This patient is not eligible for external AI processing: only unmodified '
                                        'records from the pinned curated demonstration dataset may be sent externally.')
    if task == 'draft':
        extra = {'selection': {'draft_kind': params['kind']}}
        if params['kind'] == 'encounter_summary':
            enc = next((s for s in ctx.sources if s.entry_type == 'encounter' and s.public_id == params.get('encounter')), None)
            if enc is None:
                raise AIRefused('invalid_selection', 'Choose an encounter from this patient\'s verified'
                                + (' and eligible' if provider.external else '') + ' records.')
            extra['selection']['encounter_ref'] = enc.alias
    payload = build_payload(ctx, task, extra)
    if provider.external and not ctx.sources:
        _audit(owner_public_id, patient_id, task, provider, 'denied', code='no_eligible_records')
        raise AIRefused('no_eligible_records', 'No eligible records are available for external processing.')

    estimate = 0
    if provider.external:
        if ai_state().open():
            raise AIRefused('provider_unavailable', 'The external provider failed repeatedly; paused for a few minutes.')
        estimate = budget.estimate_micro_usd(len(json.dumps(payload)), int(current_app.config['AI_MAX_OUTPUT_TOKENS']))
        if not budget.reserve(estimate):
            _audit(owner_public_id, patient_id, task, provider, 'denied', code='budget_exhausted')
            raise AIRefused('budget_exhausted', 'The daily AI request or spending limit has been reached.')
    request = ProviderRequest(task=task, payload=payload, schema=schemas.SCHEMAS[task],
                              max_output_tokens=int(current_app.config['AI_MAX_OUTPUT_TOKENS']),
                              timeout=float(current_app.config['AI_TIMEOUT_SECONDS']))
    try:
        response = provider.generate(request)
    except ProviderError as exc:
        if provider.external:
            ai_state().record_failure()
            budget.settle(estimate, estimate)   # unknown usage: charge the full reservation
        if exc.rate_limited:
            _audit(owner_public_id, patient_id, task, provider, 'failure', code='provider_rate_limited')
            raise AIRefused('provider_rate_limited', 'The AI provider is rate-limiting requests. No output was '
                                                     'produced; wait a minute before trying again.') from None
        _audit(owner_public_id, patient_id, task, provider, 'failure', code='provider_error', error=str(exc)[:80])
        raise AIRefused('provider_error', 'The AI provider did not respond successfully. No output was produced.') from None
    if provider.external:
        budget.settle(estimate, budget.actual_micro_usd(response.input_tokens, response.output_tokens, estimate))
    try:
        if not isinstance(response.text, str) or len(response.text.encode('utf-8')) > int(current_app.config['AI_MAX_OUTPUT_BYTES']):
            raise schemas.OutputInvalid('output too large')
        output = schemas.validate(json.loads(response.text), schemas.SCHEMAS[task])
    except (ValueError, schemas.OutputInvalid):
        _audit(owner_public_id, patient_id, task, provider, 'failure', code='invalid_output')
        raise AIRefused('invalid_output', 'The AI output did not match the required format and was discarded.') from None

    allowed = {s.alias: s for s in ctx.sources}
    if task == 'draft':
        items = _resolve_citations(output['sections'], allowed, gaps_section=None)
    else:
        items = _resolve_citations(output['items'], allowed)
    unsupported = sum(1 for i in items if i.unsupported or i.no_source)
    _audit(owner_public_id, patient_id, task, provider, 'success', sources=len(ctx.sources),
           unsupported=unsupported, withheld=ctx.withheld, excluded=ctx.excluded_ineligible)
    return SimpleNamespace(task=task, kind=params.get('kind'), provider=provider, ctx=ctx, status=output.get('status'),
                           title=output.get('title'), items=items, unsupported=unsupported,
                           question=extra.get('question_text'), payload=payload)
