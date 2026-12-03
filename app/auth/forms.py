"""Authentication form definitions (field allowlists and server-side validation rules).

Milestone 1 renders these forms only; submission handling arrives in Milestone 2.
"""

from __future__ import annotations

from flask import current_app
from flask_wtf import FlaskForm
from wtforms import BooleanField, EmailField, PasswordField, SelectField, StringField
from wtforms.fields.choices import SelectChoice
from wtforms.validators import DataRequired, EqualTo, Length, Regexp, ValidationError as FormValidationError

from ..security.doctor_verification import (
    DEMO_AUTHORITY,
    DEMO_AUTHORITY_LABEL,
    DEMO_LICENCE_NUMBER,
    LICENSING_AUTHORITIES,
    validate_licence,
)
from ..security.validators import ValidationError

LICENSING_CHOICES = [SelectChoice("", "Select a chamber")] + [
    SelectChoice(key, label) for key, label in LICENSING_AUTHORITIES.items()
]

PASSWORD_MIN = 15
PASSWORD_MAX = 256

SPECIALTIES = [
    SelectChoice("", "Select a specialty"),
    SelectChoice("general_practice", "General practice"),
    SelectChoice("internal_medicine", "Internal medicine"),
    SelectChoice("cardiology", "Cardiology"),
    SelectChoice("pediatrics", "Pediatrics"),
    SelectChoice("emergency_medicine", "Emergency medicine"),
    SelectChoice("endocrinology", "Endocrinology"),
    SelectChoice("other", "Other"),
]

USERNAME_RE = r"^[a-z0-9](?:[a-z0-9._-]{1,30})[a-z0-9]$"
# Pragmatic syntax check only; deliverability is proven by the confirmation email (M2).
EMAIL_RE = r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$"


class LoginForm(FlaskForm):
    username = StringField("Username", validators=[DataRequired(), Length(max=32)])
    password = PasswordField("Password", validators=[DataRequired(), Length(max=PASSWORD_MAX)])


class RegistrationForm(FlaskForm):
    full_name = StringField("Full name", validators=[DataRequired(), Length(min=2, max=120)])
    username = StringField(
        "Username",
        validators=[
            DataRequired(),
            Length(min=3, max=32),
            Regexp(USERNAME_RE, message="Use 3–32 lowercase letters, digits, dots, dashes or underscores."),
        ],
    )
    email = EmailField("Work email", validators=[DataRequired(), Regexp(EMAIL_RE, message="Enter a valid email address."), Length(max=254)])
    specialty = SelectField("Specialty", choices=SPECIALTIES, validators=[DataRequired()])
    password = PasswordField(
        "Password", validators=[DataRequired(), Length(min=PASSWORD_MIN, max=PASSWORD_MAX)]
    )
    confirm_password = PasswordField(
        "Confirm password", validators=[DataRequired(), EqualTo("password", message="Passwords do not match.")]
    )
    synthetic_only = BooleanField(
        "I will only enter synthetic (fictional) patient data in AURA.", validators=[DataRequired()]
    )

    # Professional verification: the account stays locked until an operator approves it
    # (app/security/doctor_verification.py).
    licence_authority = SelectField("Medical chamber", choices=LICENSING_CHOICES, validators=[DataRequired()])
    licence_number = StringField(
        "Licence number (LANR)",
        validators=[DataRequired(), Length(max=40)],
    )
    licence_attestation = BooleanField(
        "This is my own licence number. I understand AURA verifies my licence "
        "before my account is activated.",
        validators=[DataRequired()],
    )

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        # The demo option exists only when the configuration allows it (never in assessment).
        if self.demo_licence_enabled:
            self.licence_authority.choices = LICENSING_CHOICES + [SelectChoice(DEMO_AUTHORITY, DEMO_AUTHORITY_LABEL)]

    @property
    def demo_licence_enabled(self) -> bool:
        return bool(current_app.config.get("AURA_DEMO_LICENCE_ENABLED"))

    demo_licence_number = DEMO_LICENCE_NUMBER

    def validate_licence_number(self, field) -> None:
        try:
            claim = validate_licence(self.licence_authority.data, field.data, allow_demo=self.demo_licence_enabled)
        except ValidationError as exc:
            raise FormValidationError(str(exc)) from None
        field.data = claim.number


class ForgotPasswordForm(FlaskForm):
    email = EmailField("Email", validators=[DataRequired(), Regexp(EMAIL_RE, message="Enter a valid email address."), Length(max=254)])
