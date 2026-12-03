"""Development-only visual preview of the clinical application shell.

Registered ONLY when DEV_PREVIEW_ENABLED is true (development config). The assessment
configuration refuses to start with it enabled. These routes render static layouts and
empty states only: no data access, no invented statistics, no AI output.
They live under /dev/preview and never shadow future protected production routes.
"""

import json
from datetime import date

from flask import Blueprint, abort, redirect, render_template, url_for

bp = Blueprint("dev_preview", __name__, url_prefix="/dev/preview")

SECTIONS: dict[str, dict[str, str]] = {
    "overview": {"title": "Overview", "icon": "layout-dashboard"},
    "patients": {"title": "Patients", "icon": "users"},
    "intake": {"title": "Patient intake", "icon": "user-plus"},
    "anatomy": {"title": "Anatomy explorer", "icon": "brain"},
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


@bp.route("/intake", methods=["GET", "POST"])
def intake():
    """HL7 FHIR R4 patient intake with the 3D twin. Validates on the server (CSRF-protected
    POST) and shows the FHIR bundle it would create. Nothing is stored: patient storage,
    ownership and integrity are Milestone 3."""
    from ..clinical import terminology
    from ..clinical.intake import IntakeForm, build_bundle, consistency_warnings, vital_values

    form = IntakeForm()
    bundle_json = warnings = alerts = None
    if form.validate_on_submit():
        bundle_json = json.dumps(build_bundle(form), indent=2, ensure_ascii=False)
        warnings = consistency_warnings(form)
        alerts = terminology.vital_alerts(vital_values(form))
    return render_template(
        "dev_preview/intake.html",
        active="intake",
        section=SECTIONS["intake"],
        form=form,
        t=terminology,
        twin_data=terminology.twin_payload(),
        bundle_json=bundle_json,
        warnings=warnings,
        alerts=alerts,
        image_check=form.image.data if bundle_json else None,
        today=date.today().isoformat(),
    )


@bp.get("/anatomy")
def anatomy():
    """Body-systems explorer on the shared 3D anatomical model (educational, no data)."""
    from ..clinical.anatomy import SYSTEMS, PARTS, explorer_payload

    return render_template(
        "dev_preview/anatomy.html",
        active="anatomy",
        section=SECTIONS["anatomy"],
        systems=SYSTEMS,
        parts=PARTS,
        anatomy_data=explorer_payload(),
    )


@bp.get("/<name>")
def section(name: str):
    if name not in SECTIONS:  # allowlist: no template path is derived from user input otherwise
        abort(404)
    return render_template(f"dev_preview/{name}.html", active=name, section=SECTIONS[name])
