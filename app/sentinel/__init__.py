"""AURA Sentinel: doctor-scoped integrity status and security activity.

Everything shown is computed live from this doctor's records and authenticated audit
events. Global checkpoint verification and installation inspection remain CLI-only; the UI
shows only whether the installation is in integrity lockdown and when it was last verified.
"""
from __future__ import annotations

from flask import Blueprint, g, render_template, request

from ..security.ratelimit import RateLimited, limiter
from ..services import access, sentinel
from ..services.transactions import IntegrityLockdown, audited_write

bp = Blueprint('sentinel', __name__, url_prefix='/sentinel')


def _render(report, *, just_verified=False, recorded=None):
    recent, _has_next, recent_valid = sentinel.security_activity(g.user.public_id, page=1)
    return render_template('sentinel/overview.html', report=report, recent=recent[:10], recent_valid=recent_valid,
                           just_verified=just_verified, recorded=recorded)


@bp.get('/')
def overview():
    return _render(access.verify_doctor_records(g.user.public_id))


@bp.post('/verify')
def verify():
    if not limiter().hit('sentinel_verify_user', g.user.public_id):
        raise RateLimited()
    report = access.verify_doctor_records(g.user.public_id)
    counts = report.counts
    try:
        with audited_write() as tx:
            tx.audit(action='RECORDS_VERIFIED', outcome='success' if report.ok else 'failure',
                     actor_public_id=g.user.public_id, target_type='user', target_public_id=g.user.public_id,
                     details={'patients': counts['patient']['verified'] + counts['patient']['deleted'],
                              'entries': counts['clinical_entry']['verified'] + counts['clinical_entry']['deleted'],
                              'images': counts['patient_image']['verified'] + counts['patient_image']['deleted'],
                              'problems': len(report.problems), 'channel': 'web'})
        recorded = True
    except IntegrityLockdown:
        recorded = False
    return _render(report, just_verified=True, recorded=recorded)


@bp.get('/activity')
def activity():
    category = request.args.get('category', '')
    category = category if category in sentinel.CATEGORIES else ''
    outcome = request.args.get('outcome', '')
    outcome = outcome if outcome in sentinel.OUTCOMES else ''
    page = max(request.args.get('page', 1, type=int) or 1, 1)
    rows, has_next, all_valid = sentinel.security_activity(g.user.public_id, category=category,
                                                           outcome=outcome, page=page)
    return render_template('sentinel/activity.html', rows=rows, has_next=has_next, all_valid=all_valid,
                           page=page, category=category, outcome=outcome,
                           categories=list(sentinel.CATEGORIES), outcomes=sentinel.OUTCOMES)
