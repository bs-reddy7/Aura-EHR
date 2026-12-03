"""Public website: homepage, About EHR, About AURA."""

from flask import Blueprint, render_template

bp = Blueprint("public", __name__)


@bp.get("/")
def home():
    return render_template("public/home.html")


@bp.get("/about-ehr")
def about_ehr():
    return render_template("public/about_ehr.html")


@bp.get("/about")
def about():
    return render_template("public/about.html")


@bp.get("/journey")
def journey():
    # Purely visual page: no data, no forms. Time of day and season are computed in the
    # visitor's browser from their own clock; nothing is fetched from external services.
    return render_template("public/journey.html")
