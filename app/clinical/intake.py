"""Patient intake form (AURA intake profile on HL7 FHIR R4) and FHIR bundle builder.

Required fields follow AURA's intake profile: Patient (name, gender, birth date, postal
code, city, country), one Condition (ICD-10-GM code, SNOMED CT body site, laterality when
the site is paired, severity, clinical and verification status, category) and an explicit
allergy statement. Vital signs (LOINC) and an image are optional.

All checks run on the server (app.security.validators); browser checks are only hints.
Nothing is stored: patient storage, ownership and integrity arrive in Milestone 3, so the
development preview only validates and shows the FHIR bundle it would produce.
"""

from __future__ import annotations

import re
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal

from flask_wtf import FlaskForm
from flask_wtf.file import FileField
from wtforms import BooleanField, DateField, EmailField, RadioField, SelectField, StringField, TextAreaField
from wtforms.fields.choices import SelectChoice
from wtforms.validators import DataRequired, InputRequired, Length, Optional
from wtforms.validators import ValidationError as FormError

from ..security.validators import (
    ValidationError,
    check_image_upload,
    clean_text,
    parse_decimal,
    validate_person_name,
)
from . import terminology as t

_PHONE_RE = re.compile(r"\+?[0-9][0-9 ()/-]{5,24}")
_KVNR_RE = re.compile(r"[A-Z][0-9]{9}")
_POSTAL_RE = {"DE": r"[0-9]{5}", "AT": r"[0-9]{4}", "CH": r"[0-9]{4}", "NL": r"[0-9]{4} ?[A-Z]{2}", "FR": r"[0-9]{5}", "PL": r"[0-9]{2}-[0-9]{3}"}
_ICD_RE = re.compile(r"[A-Z][0-9]{2}(\.[0-9A-Z]{1,3})?")
MAX_AGE_YEARS = 130


def _choices(mapping: dict[str, str], placeholder: str | None = None):
    items = [SelectChoice(k, v) for k, v in mapping.items()]
    return ([SelectChoice("", placeholder)] if placeholder else []) + items


def _wrap(fn):
    """Run a security validator and turn its error into a form error."""
    def check(form, field):
        if field.data in (None, ""):
            return
        try:
            field.data = fn(field.data)
        except ValidationError as exc:
            raise FormError(str(exc)) from None
    return check


def _vital_validator(vital: t.VitalSign):
    def check(form, field):
        if field.data in (None, ""):
            field.data = None
            return
        try:
            value = parse_decimal(str(field.data), minimum=Decimal(str(vital.minimum)), maximum=Decimal(str(vital.maximum)))
        except ValidationError:
            raise FormError(f"Enter {vital.label.lower()} between {vital.minimum:g} and {vital.maximum:g} {vital.unit_label}.") from None
        if not vital.decimals and value != value.to_integral_value():
            raise FormError(f"Enter {vital.label.lower()} as a whole number.")
        field.data = value
    return check


class IntakeForm(FlaskForm):
    # ---- Patient
    family_name = StringField("Family name", validators=[DataRequired(), Length(max=80), _wrap(validate_person_name)])
    given_name = StringField("Given name(s)", validators=[DataRequired(), Length(max=80), _wrap(validate_person_name)])
    gender = RadioField("Administrative gender", choices=[SelectChoice(k, v) for k, v in t.GENDERS.items()], validators=[InputRequired(message="Choose the administrative gender.")])
    birth_date = DateField("Date of birth", validators=[InputRequired(message="Enter the date of birth.")])
    kvnr = StringField("Health insurance number (KVNR)", validators=[Optional(), Length(max=12)])
    language = SelectField("Preferred language", choices=_choices(t.LANGUAGES), default="de")

    # ---- Contact and address
    phone = StringField("Phone", validators=[Optional(), Length(max=25)])
    email = EmailField("Email", validators=[Optional(), Length(max=254)])
    address_line = StringField("Street and number", validators=[Optional(), Length(max=120), _wrap(lambda v: clean_text(v, max_length=120))])
    postal_code = StringField("Postal code", validators=[DataRequired(), Length(max=10)])
    city = StringField("City", validators=[DataRequired(), Length(max=80), _wrap(lambda v: clean_text(v, max_length=80, min_length=2))])
    country = SelectField("Country", choices=_choices(t.COUNTRIES), default="DE", validators=[DataRequired()])
    emergency_name = StringField("Emergency contact name", validators=[Optional(), Length(max=120), _wrap(validate_person_name)])
    emergency_phone = StringField("Emergency contact phone", validators=[Optional(), Length(max=25)])

    # ---- Condition
    icd_code = StringField("Diagnosis (ICD-10-GM code)", validators=[DataRequired(), Length(max=8)])
    body_site = SelectField(
        "Body site (SNOMED CT)",
        choices=[SelectChoice("", "Select the affected body site")] + [SelectChoice(r.code, f"{r.label} — {r.code}") for r in t.BODY_REGIONS],
        validators=[DataRequired(message="Choose the affected body site.")],
    )
    # No Optional(): it would stop the chain before validate_laterality runs.
    laterality = RadioField("Side", choices=[SelectChoice(k, v[1]) for k, v in t.LATERALITY.items()], validate_choice=False)
    severity = SelectField("Severity", choices=[SelectChoice("", "Select severity")] + [SelectChoice(k, f"{v[1]} — {v[0]}") for k, v in t.SEVERITY.items()], validators=[DataRequired(message="Choose the severity.")])
    clinical_status = SelectField("Clinical status", choices=_choices(t.CLINICAL_STATUS), default="active", validators=[DataRequired()])
    verification_status = RadioField("Verification status", choices=[SelectChoice(k, v) for k, v in t.VERIFICATION_STATUS.items() if k != "entered-in-error"], default="provisional", validators=[InputRequired()])
    category = SelectField("Category", choices=_choices(t.CONDITION_CATEGORIES), default="encounter-diagnosis", validators=[DataRequired()])
    onset_date = StringField("Onset date", validators=[Optional(), Length(max=10)])
    note = TextAreaField("Clinical note", validators=[Optional(), Length(max=2000), _wrap(lambda v: clean_text(v, max_length=2000, multiline=True))])

    # ---- Allergies
    no_known_allergies = BooleanField("No known allergies")
    allergies = TextAreaField("Known allergies", validators=[Length(max=500), _wrap(lambda v: clean_text(v, max_length=500, multiline=True))])

    # ---- Vital signs (LOINC), all optional
    heart_rate = StringField("Heart rate", validators=[_vital_validator(t.VITAL_BY_FIELD["heart_rate"])])
    systolic_bp = StringField("Systolic BP", validators=[_vital_validator(t.VITAL_BY_FIELD["systolic_bp"])])
    diastolic_bp = StringField("Diastolic BP", validators=[_vital_validator(t.VITAL_BY_FIELD["diastolic_bp"])])
    respiratory_rate = StringField("Respiratory rate", validators=[_vital_validator(t.VITAL_BY_FIELD["respiratory_rate"])])
    oxygen_saturation = StringField("SpO₂", validators=[_vital_validator(t.VITAL_BY_FIELD["oxygen_saturation"])])
    body_temperature = StringField("Temperature", validators=[_vital_validator(t.VITAL_BY_FIELD["body_temperature"])])
    body_weight = StringField("Weight", validators=[_vital_validator(t.VITAL_BY_FIELD["body_weight"])])
    body_height = StringField("Height", validators=[_vital_validator(t.VITAL_BY_FIELD["body_height"])])

    # ---- Attachment (validated, never stored in this preview)
    image = FileField("Clinical image (optional)")

    synthetic_only = BooleanField("This patient is fictional (synthetic data only).", validators=[DataRequired(message="Confirm that the patient is fictional.")])

    # ---------------------------------------------------------------- field checks

    def validate_birth_date(self, field):
        today = date.today()
        if field.data > today:
            raise FormError("The date of birth cannot be in the future.")
        if field.data.year < today.year - MAX_AGE_YEARS:
            raise FormError(f"The date of birth is more than {MAX_AGE_YEARS} years ago.")

    def validate_kvnr(self, field):
        if field.data:
            value = field.data.strip().upper()
            if not _KVNR_RE.fullmatch(value):
                raise FormError("A KVNR is one capital letter followed by 9 digits, e.g. A123456789.")
            field.data = value

    def validate_phone(self, field):
        if field.data and not _PHONE_RE.fullmatch(field.data.strip()):
            raise FormError("Enter a phone number with digits, spaces, + ( ) / or -.")

    validate_emergency_phone = validate_phone

    def validate_email(self, field):
        if field.data and not re.fullmatch(r"[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}", field.data.strip()):
            raise FormError("Enter a valid email address.")

    def validate_postal_code(self, field):
        pattern = _POSTAL_RE.get(self.country.data)
        value = field.data.strip().upper()
        if pattern and not re.fullmatch(pattern, value):
            raise FormError(f"This is not a valid postal code for {t.COUNTRIES.get(self.country.data, 'this country')}.")
        field.data = value

    def validate_icd_code(self, field):
        code = t.normalise_icd(field.data)
        if not _ICD_RE.fullmatch(code):
            raise FormError("Use the ICD-10-GM format, e.g. S82.1 or I21.9.")
        field.data = code

    def validate_laterality(self, field):
        if field.data and field.data not in t.LATERALITY:
            raise FormError("Choose left, right or both.")
        region = t.REGION_BY_CODE.get(self.body_site.data)
        if region and region.lateral and not field.data:
            raise FormError(f"Choose the side: {region.label.lower()} is a paired body site.")
        if region and not region.lateral and field.data:
            field.data = None  # side is meaningless for unpaired sites; drop it

    def validate_onset_date(self, field):
        if not field.data:
            return
        try:
            onset = date.fromisoformat(field.data.strip())
        except ValueError:
            raise FormError("Use the date picker or the format YYYY-MM-DD.") from None
        if onset > date.today():
            raise FormError("The onset date cannot be in the future.")
        if self.birth_date.data and onset < self.birth_date.data:
            raise FormError("The onset date cannot be before the date of birth.")
        field.data = onset.isoformat()

    def validate_allergies(self, field):
        if self.no_known_allergies.data and field.data:
            raise FormError("Either tick “No known allergies” or list the allergies, not both.")
        if not self.no_known_allergies.data and not field.data:
            raise FormError("List the known allergies, or tick “No known allergies”.")

    def validate_diastolic_bp(self, field):
        if field.data is not None and self.systolic_bp.data is not None and field.data >= self.systolic_bp.data:
            raise FormError("Diastolic pressure must be lower than systolic pressure.")
        if (field.data is None) != (self.systolic_bp.data is None) and not self.systolic_bp.errors:
            raise FormError("Enter both systolic and diastolic pressure.")

    def validate_image(self, field):
        upload = field.data
        if not upload or not getattr(upload, "filename", ""):
            field.data = None
            return
        data = upload.read()
        try:
            field.data = check_image_upload(data, upload.filename)
        except ValidationError as exc:
            raise FormError(str(exc)) from None


# ---------------------------------------------------------------- consistency hints


def consistency_warnings(form: IntakeForm) -> list[str]:
    """Logic checks that do not block saving but ask the doctor to double-check."""
    warnings = []
    suggested = t.suggest_region(form.icd_code.data or "")
    chosen = t.REGION_BY_CODE.get(form.body_site.data)
    if suggested and chosen and suggested != chosen.region:
        expected = t.REGION_BY_ID[suggested].label.lower()
        warnings.append(f"ICD-10-GM {form.icd_code.data} usually concerns the {expected}, but the body site is {chosen.label.lower()}. Please double-check.")
    if form.icd_code.data and form.icd_code.data not in t.ICD_BY_CODE:
        warnings.append(f"{form.icd_code.data} is not in AURA's demo catalogue. Check the code against the BfArM ICD-10-GM browser.")
    return warnings


def vital_values(form: IntakeForm) -> dict[str, float]:
    return {v.field: float(getattr(form, v.field).data) for v in t.VITAL_SIGNS if getattr(form, v.field).data is not None}


# ---------------------------------------------------------------- FHIR R4 bundle


def _coding(system: str, code: str, display: str) -> dict:
    return {"system": system, "code": code, "display": display}


def _quantity(value: Decimal, vital: t.VitalSign) -> dict:
    number = float(value) if vital.decimals else int(value)
    return {"value": number, "unit": vital.unit_label, "system": t.UCUM, "code": vital.unit}


def build_bundle(form: IntakeForm, now: datetime | None = None) -> dict:
    """FHIR R4 collection Bundle: Patient, Condition, AllergyIntolerance, Observations."""
    now = now or datetime.now(timezone.utc)
    stamp = now.replace(microsecond=0).isoformat().replace("+00:00", "Z")
    ids = {name: f"urn:uuid:{uuid.uuid4()}" for name in ("patient", "condition", "allergy")}
    patient_ref = {"reference": ids["patient"]}

    patient: dict = {
        "resourceType": "Patient",
        "identifier": [{"system": "urn:aura:patient-id", "value": ids["patient"].removeprefix("urn:uuid:")}],
        "active": True,
        "name": [{"use": "official", "family": form.family_name.data, "given": form.given_name.data.split()}],
        "gender": form.gender.data,
        "birthDate": form.birth_date.data.isoformat(),
        "address": [{
            "use": "home",
            **({"line": [form.address_line.data]} if form.address_line.data else {}),
            "postalCode": form.postal_code.data,
            "city": form.city.data,
            "country": form.country.data,
        }],
        "communication": [{"language": {"coding": [{"system": t.BCP47, "code": form.language.data}]}, "preferred": True}],
    }
    if form.kvnr.data:
        patient["identifier"].append({"system": t.KVID10, "value": form.kvnr.data})
    telecom = []
    if form.phone.data:
        telecom.append({"system": "phone", "value": form.phone.data.strip()})
    if form.email.data:
        telecom.append({"system": "email", "value": form.email.data.strip()})
    if telecom:
        patient["telecom"] = telecom
    if form.emergency_name.data or form.emergency_phone.data:
        contact: dict = {"relationship": [{"coding": [{"system": t.V2_RELATIONSHIP, "code": "C", "display": "Emergency Contact"}]}]}
        if form.emergency_name.data:
            contact["name"] = {"text": form.emergency_name.data}
        if form.emergency_phone.data:
            contact["telecom"] = [{"system": "phone", "value": form.emergency_phone.data.strip()}]
        patient["contact"] = [contact]

    region = t.REGION_BY_CODE[form.body_site.data]
    body_site: dict = {"coding": [_coding(t.SNOMED, region.code, region.display)], "text": region.label}
    if form.laterality.data:
        side_code, side_display = t.LATERALITY[form.laterality.data]
        body_site["text"] = f"{side_display} {region.label.lower()}" if form.laterality.data != "both" else f"Both {region.label.lower()}s"
        body_site["extension"] = [{"url": t.LATERALITY_EXTENSION, "valueCoding": _coding(t.SNOMED, side_code, side_display)}]
    diagnosis = t.ICD_BY_CODE.get(form.icd_code.data)
    severity_code, severity_display = t.SEVERITY[form.severity.data]
    condition: dict = {
        "resourceType": "Condition",
        "clinicalStatus": {"coding": [{"system": t.CONDITION_CLINICAL, "code": form.clinical_status.data}]},
        "verificationStatus": {"coding": [{"system": t.CONDITION_VER_STATUS, "code": form.verification_status.data}]},
        "category": [{"coding": [{"system": t.CONDITION_CATEGORY, "code": form.category.data}]}],
        "severity": {"coding": [_coding(t.SNOMED, severity_code, severity_display)]},
        "code": {"coding": [{"system": t.ICD10GM, "code": form.icd_code.data, **({"display": diagnosis.display} if diagnosis else {})}]},
        "bodySite": [body_site],
        "subject": patient_ref,
        "recordedDate": stamp,
    }
    if form.onset_date.data:
        condition["onsetDateTime"] = form.onset_date.data
    if form.note.data:
        condition["note"] = [{"text": form.note.data}]

    allergy: dict = {
        "resourceType": "AllergyIntolerance",
        "clinicalStatus": {"coding": [{"system": t.ALLERGY_CLINICAL, "code": "active"}]},
        "verificationStatus": {"coding": [{"system": t.ALLERGY_VERIFICATION, "code": "unconfirmed"}]},
        "patient": patient_ref,
        "recordedDate": stamp,
    }
    if form.no_known_allergies.data:
        allergy["code"] = {"coding": [_coding(t.SNOMED, *t.NO_KNOWN_ALLERGY)]}
    else:
        allergy["code"] = {"text": form.allergies.data}

    entries = [
        {"fullUrl": ids["patient"], "resource": patient},
        {"fullUrl": ids["condition"], "resource": condition},
        {"fullUrl": ids["allergy"], "resource": allergy},
    ]

    vital_category = [{"coding": [{"system": t.OBSERVATION_CATEGORY, "code": "vital-signs", "display": "Vital Signs"}]}]
    systolic, diastolic = form.systolic_bp.data, form.diastolic_bp.data
    for vital in t.VITAL_SIGNS:
        value = getattr(form, vital.field).data
        if value is None or vital.field in ("systolic_bp", "diastolic_bp"):
            continue
        entries.append({"fullUrl": f"urn:uuid:{uuid.uuid4()}", "resource": {
            "resourceType": "Observation", "status": "final", "category": vital_category,
            "code": {"coding": [_coding(t.LOINC, vital.loinc, vital.display)]},
            "subject": patient_ref, "effectiveDateTime": stamp, "valueQuantity": _quantity(value, vital),
        }})
    if systolic is not None and diastolic is not None:
        components = [
            {"code": {"coding": [_coding(t.LOINC, v.loinc, v.display)]}, "valueQuantity": _quantity(getattr(form, v.field).data, v)}
            for v in (t.VITAL_BY_FIELD["systolic_bp"], t.VITAL_BY_FIELD["diastolic_bp"])
        ]
        entries.append({"fullUrl": f"urn:uuid:{uuid.uuid4()}", "resource": {
            "resourceType": "Observation", "status": "final", "category": vital_category,
            "code": {"coding": [_coding(t.LOINC, *t.BLOOD_PRESSURE_PANEL)]},
            "subject": patient_ref, "effectiveDateTime": stamp, "component": components,
        }})

    return {"resourceType": "Bundle", "type": "collection", "timestamp": stamp, "entry": entries}
