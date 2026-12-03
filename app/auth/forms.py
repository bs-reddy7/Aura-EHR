"""Authentication and account forms: explicit field allowlists + server-side validation.

Each form declares exactly the fields a request may set. Services receive individual
validated values, never ``request.form``. Password strength rules are applied by
app.security.passwords.policy_errors in the views (they need account context).
"""

from __future__ import annotations

from email_validator import EmailNotValidError, validate_email
from flask_wtf import FlaskForm
from wtforms import BooleanField, EmailField, HiddenField, PasswordField, SelectField, StringField
from wtforms.fields.choices import SelectChoice
from wtforms.validators import DataRequired, EqualTo, Length, Regexp, ValidationError

from ..security.passwords import PASSWORD_MAX, PASSWORD_MIN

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
SPECIALTY_LABELS = {c.value: c.label for c in SPECIALTIES if c.value}

USERNAME_RE = r"^[a-z0-9](?:[a-z0-9._-]{1,30})[a-z0-9]$"
TOKEN_RE = r"^[A-Za-z0-9_-]{43}$"
NAME_RE = r"^[^\x00-\x1f\x7f<>]+$"


class EmailAddress:
    """RFC-compliant syntax check (email-validator, no DNS/network); normalises the value."""

    def __call__(self, form, field):
        try:
            result = validate_email(field.data or "", check_deliverability=False)
        except EmailNotValidError as exc:
            raise ValidationError("Enter a valid email address.") from exc
        field.data = result.normalized.lower()


def _password_field(label: str) -> PasswordField:
    return PasswordField(label, validators=[DataRequired(), Length(max=PASSWORD_MAX)])


def _new_password_field(label: str = "Password") -> PasswordField:
    return PasswordField(
        label,
        validators=[
            DataRequired(),
            Length(min=PASSWORD_MIN, max=PASSWORD_MAX, message=f"Use {PASSWORD_MIN}–{PASSWORD_MAX} characters."),
        ],
    )


class LoginForm(FlaskForm):
    username = StringField("Username", validators=[DataRequired(), Length(max=64)])
    password = _password_field("Password")
    next = HiddenField()


class RegistrationForm(FlaskForm):
    full_name = StringField(
        "Full name",
        validators=[DataRequired(), Length(min=2, max=120), Regexp(NAME_RE, message="Remove unsupported characters.")],
    )
    username = StringField(
        "Username",
        validators=[
            DataRequired(),
            Length(min=3, max=32),
            Regexp(USERNAME_RE, message="Use 3–32 lowercase letters, digits, dots, dashes or underscores."),
        ],
    )
    email = EmailField("Work email", validators=[DataRequired(), Length(max=254), EmailAddress()])
    specialty = SelectField("Specialty", choices=SPECIALTIES, validators=[DataRequired()])
    password = _new_password_field()
    confirm_password = PasswordField(
        "Confirm password", validators=[DataRequired(), EqualTo("password", message="Passwords do not match.")]
    )
    synthetic_only = BooleanField(
        "I will only enter synthetic (fictional) patient data in AURA.", validators=[DataRequired()]
    )


class EmailForm(FlaskForm):
    email = EmailField("Email", validators=[DataRequired(), Length(max=254), EmailAddress()])


class TokenForm(FlaskForm):
    token = HiddenField(validators=[DataRequired(), Regexp(TOKEN_RE)])


class ResetPasswordForm(FlaskForm):
    token = HiddenField(validators=[DataRequired(), Regexp(TOKEN_RE)])
    password = _new_password_field("New password")
    confirm_password = PasswordField(
        "Confirm new password", validators=[DataRequired(), EqualTo("password", message="Passwords do not match.")]
    )


class ChangePasswordForm(FlaskForm):
    current_password = _password_field("Current password")
    password = _new_password_field("New password")
    confirm_password = PasswordField(
        "Confirm new password", validators=[DataRequired(), EqualTo("password", message="Passwords do not match.")]
    )


class ProfileForm(FlaskForm):
    full_name = StringField(
        "Full name",
        validators=[DataRequired(), Length(min=2, max=120), Regexp(NAME_RE, message="Remove unsupported characters.")],
    )
    specialty = SelectField("Specialty", choices=SPECIALTIES, validators=[DataRequired()])


class ActionForm(FlaskForm):
    """CSRF-only form for POST buttons (logout, revoke session)."""
