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
