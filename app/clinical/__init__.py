"""AURA Clinical. Milestone 2 provides only the authenticated dashboard; patient records
arrive in Milestone 3 and must resolve every resource through app.services.access."""

from __future__ import annotations

from flask import Blueprint, g, render_template

from ..auth.forms import SPECIALTY_LABELS
from ..services import accounts

bp = Blueprint("clinical", __name__)


@bp.get("/dashboard")
def dashboard():
    return render_template(
        "clinical/dashboard.html",
        active_sessions=len(accounts.active_sessions(g.user)),
        specialty_label=SPECIALTY_LABELS.get(g.user.specialty, g.user.specialty),
    )
