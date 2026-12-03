"""Development-only visual preview of the clinical application shell.

Registered ONLY when DEV_PREVIEW_ENABLED is true (development config). The assessment
configuration refuses to start with it enabled. These routes render static layouts and
empty states only: no data access, no invented statistics, no AI output.
They live under /dev/preview and never shadow future protected production routes.
"""

from flask import Blueprint, abort, redirect, render_template, url_for

bp = Blueprint("dev_preview", __name__, url_prefix="/dev/preview")

SECTIONS: dict[str, dict[str, str]] = {
    "overview": {"title": "Overview", "icon": "layout-dashboard"},
    "patients": {"title": "Patients", "icon": "users"},
    "records": {"title": "Clinical records", "icon": "file-text"},
    "appointments": {"title": "Appointments", "icon": "calendar"},
    "intelligence": {"title": "AURA Intelligence", "icon": "sparkles"},
    "sentinel": {"title": "AURA Sentinel", "icon": "shield-check"},
    "settings": {"title": "Settings", "icon": "settings"},
}


@bp.app_context_processor
def _inject_sections():
    return {"preview_sections": SECTIONS}


@bp.get("/")
def index():
    return redirect(url_for("dev_preview.section", name="overview"))


@bp.get("/csp-spike")
def csp_spike():
    return render_template("dev_preview/csp_spike.html", active="csp-spike")


@bp.get("/<name>")
def section(name: str):
    if name not in SECTIONS:  # allowlist: no template path is derived from user input otherwise
        abort(404)
    return render_template(f"dev_preview/{name}.html", active=name, section=SECTIONS[name])
