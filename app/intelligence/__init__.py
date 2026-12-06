"""AURA Intelligence routes: briefing, curated Q&A and physician-reviewed drafts.

Every AI operation goes through services/ai/gateway.py; every draft change goes through
services/ai/drafts.py (signed state, audited, checkpointed). Generation is POST + CSRF
because it consumes rate-limit and budget capacity and writes an audit event.
"""
from __future__ import annotations

from flask import Blueprint, abort, g, redirect, render_template, request, url_for

from ..services import access, records
from ..services.ai import drafts, gateway
from ..services.ai.gateway import CURATED_QUESTIONS, DRAFT_KINDS, AIRefused
from ..services.entry_types import EntryValidationError
from ..services.transactions import audited_write, report_integrity_failure

bp = Blueprint('intelligence', __name__)

REFUSAL_STATUS = {'provider_unavailable': 503, 'provider_error': 502, 'provider_rate_limited': 503,
                  'invalid_output': 502,
                  'budget_exhausted': 429, 'not_eligible': 403, 'no_eligible_records': 403,
                  'free_text_not_allowed': 400, 'invalid_question': 400, 'invalid_selection': 400,
                  'invalid_task': 400, 'context_too_large': 400, 'unauthenticated': 401}


def _not_found(patient_id):
    with audited_write() as tx:
        tx.audit(action='PATIENT_ACCESS_DENIED', outcome='denied', actor_public_id=g.user.public_id,
                 target_type='patient', target_public_id=records.safe_public_id(patient_id))
    abort(404)


def _workspace(patient_id, *, error=None, status=200):
    status_info = gateway.provider_status()
    ctx = gateway.prepare(g.user.public_id, patient_id, external=status_info['external'])
    if ctx is None:
        _not_found(patient_id)
    patient_drafts, drafts_withheld = drafts.list_drafts(g.user.public_id, patient_id)
    encounters = [s for s in ctx.sources if s.entry_type == 'encounter']
    return render_template('intelligence/workspace.html', patient=ctx.patient, ctx=ctx, provider=status_info,
                           questions=CURATED_QUESTIONS, draft_kinds=DRAFT_KINDS, encounters=encounters,
                           drafts=patient_drafts, drafts_withheld=drafts_withheld, error=error), status


@bp.get('/patients/<patient_id>/intelligence')
def workspace(patient_id):
    return _workspace(patient_id)


def _run(patient_id, task, params):
    try:
        result = gateway.run(task, g.user.public_id, patient_id, params)
    except AIRefused as exc:
        return None, _workspace(patient_id, error=exc, status=REFUSAL_STATUS.get(exc.code, 400))
    if result is None:
        _not_found(patient_id)
    return result, None


@bp.post('/patients/<patient_id>/intelligence/briefing')
def briefing(patient_id):
    result, failed = _run(patient_id, 'briefing', {})
    if failed:
        return failed
    return render_template('intelligence/result.html', patient=result.ctx.patient, result=result)


@bp.post('/patients/<patient_id>/intelligence/ask')
def ask(patient_id):
    params = {'question': request.form.get('question', ''), 'free_text': request.form.get('free_text', '')}
    result, failed = _run(patient_id, 'qa', params)
    if failed:
        return failed
    return render_template('intelligence/result.html', patient=result.ctx.patient, result=result)


@bp.post('/patients/<patient_id>/intelligence/drafts')
def draft_create(patient_id):
    params = {'kind': request.form.get('kind', ''), 'encounter': request.form.get('encounter', '')}
    result, failed = _run(patient_id, 'draft', params)
    if failed:
        return failed
    try:
        draft_id = drafts.create_draft(g.user.public_id, patient_id, result)
    except EntryValidationError:
        return _workspace(patient_id, error=AIRefused('invalid_output', 'The generated draft was empty or invalid.'),
                          status=502)
    if draft_id is None:
        abort(404)
    return redirect(url_for('intelligence.draft_detail', patient_id=patient_id, draft_id=draft_id))


def _load_draft(patient_id, draft_id):
    found = drafts.owned_draft(g.user.public_id, patient_id, draft_id)
    if found is None:
        if access.owned_patient(g.user.public_id, patient_id) is None:
            _not_found(patient_id)
        with audited_write() as tx:
            tx.audit(action='AI_DRAFT_ACCESS_DENIED', outcome='denied', actor_public_id=g.user.public_id,
                     target_type='ai_draft', target_public_id=records.safe_public_id(draft_id),
                     patient_public_id=records.safe_public_id(patient_id))
        abort(404)
    return found


@bp.get('/patients/<patient_id>/intelligence/drafts/<draft_id>')
def draft_detail(patient_id, draft_id):
    patient, draft = _load_draft(patient_id, draft_id)
    return render_template('intelligence/draft.html', patient=patient, draft=draft, errors={})


def _expected():
    try:
        return int(request.form.get('expected_version_no', ''))
    except ValueError:
        abort(400)


def _draft_change(patient_id, draft_id, call):
    try:
        outcome = call()
    except records.StaleRecord:
        abort(409)
    except records.RecordIntegrityError:
        report_integrity_failure('ai_draft', records.safe_public_id(draft_id) or 'invalid',
                                 'verification_failed', g.user.public_id)
        abort(404)
    if outcome is None:
        abort(404)
    return outcome


@bp.post('/patients/<patient_id>/intelligence/drafts/<draft_id>/edit')
def draft_edit(patient_id, draft_id):
    expected = _expected()
    title, body = request.form.get('title', ''), request.form.get('body', '')
    try:
        _draft_change(patient_id, draft_id, lambda: drafts.edit_draft(
            g.user.public_id, patient_id, draft_id, expected, title=title, body=body))
    except EntryValidationError as exc:
        patient, draft = _load_draft(patient_id, draft_id)
        draft.title, draft.body = title, body
        return render_template('intelligence/draft.html', patient=patient, draft=draft, errors=exc.errors), 400
    return redirect(url_for('intelligence.draft_detail', patient_id=patient_id, draft_id=draft_id))


@bp.post('/patients/<patient_id>/intelligence/drafts/<draft_id>/reject')
def draft_reject(patient_id, draft_id):
    expected = _expected()
    _draft_change(patient_id, draft_id, lambda: drafts.reject_draft(g.user.public_id, patient_id, draft_id, expected))
    return redirect(url_for('intelligence.draft_detail', patient_id=patient_id, draft_id=draft_id))


@bp.post('/patients/<patient_id>/intelligence/drafts/<draft_id>/approve')
def draft_approve(patient_id, draft_id):
    expected = _expected()
    if request.form.get('confirm_review') != 'y':
        patient, draft = _load_draft(patient_id, draft_id)
        return render_template('intelligence/draft.html', patient=patient, draft=draft,
                               errors={'confirm_review': 'Confirm that you have reviewed the draft.'}), 400
    note_id = _draft_change(patient_id, draft_id, lambda: drafts.approve_draft(
        g.user.public_id, patient_id, draft_id, expected))
    return redirect(url_for('clinical.entry_detail', patient_id=patient_id, entry_id=note_id))


@bp.get('/intelligence/')
def drafts_overview():
    items, withheld = drafts.list_drafts(g.user.public_id)
    return render_template('intelligence/drafts.html', drafts=items, withheld=withheld)
