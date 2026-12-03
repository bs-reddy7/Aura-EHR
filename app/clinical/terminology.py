"""Clinical terminology for the HL7 FHIR R4 intake (curated subsets).

One source of truth for the intake form, the server-side checks, the FHIR bundle and the
3D twin (sent to the browser as a JSON data block):

* SNOMED CT body structures (Condition.bodySite) mapped to 3D twin regions.
* ICD-10-GM diagnoses (Condition.code) with the body region each one usually concerns,
  plus chapter/block ranges used when a code is not in the curated list.
* LOINC vital signs (Observation.code) with UCUM units, accepted input ranges and the
  thresholds that make the twin highlight an organ.
* FHIR value sets used by Patient and Condition.

These are small curated subsets for an educational prototype with synthetic data. Codes
were selected from the public code systems; verify them against the official browsers
(SNOMED CT, BfArM ICD-10-GM, LOINC) before any real clinical use.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

SNOMED = "http://snomed.info/sct"
ICD10GM = "http://fhir.de/CodeSystem/bfarm/icd-10-gm"
LOINC = "http://loinc.org"
UCUM = "http://unitsofmeasure.org"
KVID10 = "http://fhir.de/sid/gkv/kvid-10"
BCP47 = "urn:ietf:bcp:47"
CONDITION_CLINICAL = "http://terminology.hl7.org/CodeSystem/condition-clinical"
CONDITION_VER_STATUS = "http://terminology.hl7.org/CodeSystem/condition-ver-status"
CONDITION_CATEGORY = "http://terminology.hl7.org/CodeSystem/condition-category"
OBSERVATION_CATEGORY = "http://terminology.hl7.org/CodeSystem/observation-category"
ALLERGY_CLINICAL = "http://terminology.hl7.org/CodeSystem/allergyintolerance-clinical"
ALLERGY_VERIFICATION = "http://terminology.hl7.org/CodeSystem/allergyintolerance-verification"
V2_RELATIONSHIP = "http://terminology.hl7.org/CodeSystem/v2-0131"
# AURA-local extension for laterality (FHIR R4 has no core bodySite laterality element).
LATERALITY_EXTENSION = "urn:aura:fhir:extension:body-site-laterality"


# ---------------------------------------------------------------- body sites (SNOMED CT)

@dataclass(frozen=True)
class BodyRegion:
    region: str      # 3D twin region id
    code: str        # SNOMED CT concept id
    display: str     # SNOMED CT preferred term
    label: str       # short label for the UI
    lateral: bool    # requires left/right/both
    organ: bool      # internal organ (selected in "organs" mode of the twin)


BODY_REGIONS: tuple[BodyRegion, ...] = (
    BodyRegion("head", "69536005", "Head structure", "Head", False, False),
    BodyRegion("brain", "12738006", "Brain structure", "Brain", False, True),
    BodyRegion("neck", "45048000", "Neck structure", "Neck", False, False),
    BodyRegion("chest", "51185008", "Thoracic structure", "Chest", False, False),
    BodyRegion("heart", "80891009", "Heart structure", "Heart", False, True),
    BodyRegion("lung", "39607008", "Lung structure", "Lung", True, True),
    BodyRegion("abdomen", "113345001", "Abdominal structure", "Abdomen", False, False),
    BodyRegion("liver", "10200004", "Liver structure", "Liver", False, True),
    BodyRegion("stomach", "69695003", "Stomach structure", "Stomach", False, True),
    BodyRegion("kidney", "64033007", "Kidney structure", "Kidney", True, True),
    BodyRegion("appendix", "66754008", "Appendix structure", "Appendix", False, True),
    BodyRegion("pelvis", "12921003", "Pelvic structure", "Pelvis", False, False),
    BodyRegion("back", "77568009", "Back structure, excluding buttocks", "Back", False, False),
    BodyRegion("shoulder", "16982005", "Shoulder region structure", "Shoulder", True, False),
    BodyRegion("upper_arm", "40983000", "Upper arm structure", "Upper arm", True, False),
    BodyRegion("forearm", "14975008", "Forearm structure", "Forearm", True, False),
    BodyRegion("wrist", "8205005", "Wrist region structure", "Wrist", True, False),
    BodyRegion("hand", "85562004", "Hand structure", "Hand", True, False),
    BodyRegion("hip", "29836001", "Hip region structure", "Hip", True, False),
    BodyRegion("thigh", "68367000", "Thigh structure", "Thigh", True, False),
    BodyRegion("knee", "72696002", "Knee region structure", "Knee", True, False),
    BodyRegion("lower_leg", "30021000", "Lower leg structure", "Lower leg", True, False),
    BodyRegion("ankle", "344001", "Ankle region structure", "Ankle", True, False),
    BodyRegion("foot", "56459004", "Foot structure", "Foot", True, False),
    BodyRegion("skin", "39937001", "Skin structure", "Skin (whole body)", False, False),
)
REGION_BY_CODE = {r.code: r for r in BODY_REGIONS}
REGION_BY_ID = {r.region: r for r in BODY_REGIONS}

LATERALITY = {
    "left": ("7771000", "Left"),
    "right": ("24028007", "Right"),
    "both": ("51440002", "Right and left"),
}

SEVERITY = {
    "mild": ("255604002", "Mild"),
    "moderate": ("6736007", "Moderate"),
    "severe": ("24484000", "Severe"),
}

# ---------------------------------------------------------------- FHIR value sets

GENDERS = {"female": "Female", "male": "Male", "other": "Other", "unknown": "Unknown"}
CLINICAL_STATUS = {
    "active": "Active", "recurrence": "Recurrence", "relapse": "Relapse",
    "inactive": "Inactive", "remission": "Remission", "resolved": "Resolved",
}
VERIFICATION_STATUS = {
    "unconfirmed": "Unconfirmed", "provisional": "Provisional", "differential": "Differential",
    "confirmed": "Confirmed", "refuted": "Refuted", "entered-in-error": "Entered in error",
}
CONDITION_CATEGORIES = {"encounter-diagnosis": "Encounter diagnosis", "problem-list-item": "Problem list item"}
LANGUAGES = {"de": "German", "en": "English", "tr": "Turkish", "ar": "Arabic", "ru": "Russian", "pl": "Polish", "uk": "Ukrainian", "fr": "French"}
COUNTRIES = {"DE": "Germany", "AT": "Austria", "CH": "Switzerland", "NL": "Netherlands", "FR": "France", "PL": "Poland"}

NO_KNOWN_ALLERGY = ("716186003", "No known allergy")

# ---------------------------------------------------------------- ICD-10-GM


@dataclass(frozen=True)
class Diagnosis:
    code: str
    display: str
    region: str


ICD_CATALOGUE: tuple[Diagnosis, ...] = (
    Diagnosis("S06.0", "Gehirnerschütterung (concussion)", "brain"),
    Diagnosis("I63.9", "Hirninfarkt, nicht näher bezeichnet (cerebral infarction)", "brain"),
    Diagnosis("G43.9", "Migräne, nicht näher bezeichnet (migraine)", "head"),
    Diagnosis("S02.0", "Schädeldachfraktur (fracture of vault of skull)", "head"),
    Diagnosis("S13.4", "Verstauchung und Zerrung der Halswirbelsäule (neck sprain)", "neck"),
    Diagnosis("I21.9", "Akuter Myokardinfarkt, nicht näher bezeichnet (acute myocardial infarction)", "heart"),
    Diagnosis("I48.9", "Vorhofflimmern und Vorhofflattern, nicht näher bezeichnet (atrial fibrillation)", "heart"),
    Diagnosis("J18.9", "Pneumonie, nicht näher bezeichnet (pneumonia)", "lung"),
    Diagnosis("J45.9", "Asthma bronchiale, nicht näher bezeichnet (asthma)", "lung"),
    Diagnosis("S22.3", "Rippenfraktur (fracture of rib)", "chest"),
    Diagnosis("K35.8", "Akute Appendizitis, sonstige und nicht näher bezeichnet (acute appendicitis)", "appendix"),
    Diagnosis("K25.9", "Ulcus ventriculi (gastric ulcer)", "stomach"),
    Diagnosis("K76.0", "Fettleber (fatty liver)", "liver"),
    Diagnosis("N20.0", "Nierenstein (kidney stone)", "kidney"),
    Diagnosis("N39.0", "Harnwegsinfektion, Lokalisation nicht näher bezeichnet (urinary tract infection)", "pelvis"),
    Diagnosis("M54.5", "Kreuzschmerz (low back pain)", "back"),
    Diagnosis("S42.0", "Fraktur der Klavikula (fracture of clavicle)", "shoulder"),
    Diagnosis("S43.0", "Luxation des Schultergelenkes (dislocation of shoulder)", "shoulder"),
    Diagnosis("S52.5", "Distale Fraktur des Radius (fracture of distal radius)", "wrist"),
    Diagnosis("S62.6", "Fraktur eines sonstigen Fingers (fracture of finger)", "hand"),
    Diagnosis("S72.0", "Schenkelhalsfraktur (fracture of neck of femur)", "hip"),
    Diagnosis("S83.5", "Verstauchung und Zerrung des Kreuzbandes (cruciate ligament sprain)", "knee"),
    Diagnosis("S82.1", "Fraktur des proximalen Endes der Tibia (fracture of upper end of tibia)", "lower_leg"),
    Diagnosis("S93.4", "Verstauchung und Zerrung des oberen Sprunggelenkes (ankle sprain)", "ankle"),
    Diagnosis("E11.74", "Diabetes mellitus Typ 2 mit diabetischem Fußsyndrom (diabetic foot)", "foot"),
    Diagnosis("L03.11", "Phlegmone an der unteren Extremität (cellulitis of lower limb)", "lower_leg"),
    Diagnosis("T30.0", "Verbrennung, Körperregion nicht näher bezeichnet (burn)", "skin"),
)
ICD_BY_CODE = {d.code: d for d in ICD_CATALOGUE}

# (first code, last code, region) on the 3-character category, inclusive. Order matters:
# more specific blocks first. Injury blocks S00–S99 follow the ICD-10 body-region layout.
ICD_RANGES: tuple[tuple[str, str, str], ...] = (
    ("S06", "S06", "brain"), ("S00", "S09", "head"), ("S10", "S19", "neck"),
    ("S20", "S29", "chest"), ("S30", "S39", "abdomen"), ("S40", "S49", "upper_arm"),
    ("S50", "S59", "forearm"), ("S60", "S69", "hand"), ("S70", "S79", "thigh"),
    ("S80", "S89", "lower_leg"), ("S90", "S99", "foot"),
    ("I20", "I52", "heart"), ("I60", "I69", "brain"), ("G40", "G47", "head"),
    ("J09", "J18", "lung"), ("J40", "J47", "lung"), ("J80", "J99", "lung"),
    ("K20", "K31", "stomach"), ("K35", "K38", "appendix"), ("K70", "K77", "liver"),
    ("N17", "N23", "kidney"), ("N30", "N39", "pelvis"), ("M54", "M54", "back"),
    ("T20", "T32", "skin"), ("L00", "L99", "skin"),
)


def normalise_icd(code: str) -> str:
    return code.strip().upper().replace(" ", "")


def suggest_region(icd_code: str) -> str | None:
    """Body region an ICD-10-GM code usually concerns (curated code, then block range)."""
    code = normalise_icd(icd_code)
    if code in ICD_BY_CODE:
        return ICD_BY_CODE[code].region
    category = code[:3]
    for first, last, region in ICD_RANGES:
        if first <= category <= last:
            return region
    return None


# ---------------------------------------------------------------- LOINC vital signs


@dataclass(frozen=True)
class VitalSign:
    field: str
    loinc: str
    display: str
    label: str
    unit: str        # UCUM code
    unit_label: str
    minimum: float   # accepted input range (rejects typos such as 1200 bpm or negatives)
    maximum: float
    decimals: bool
    alert_low: float | None   # twin highlights the organ outside [alert_low, alert_high]
    alert_high: float | None
    organ: str | None


VITAL_SIGNS: tuple[VitalSign, ...] = (
    VitalSign("heart_rate", "8867-4", "Heart rate", "Heart rate", "/min", "bpm", 20, 250, False, 50, 120, "heart"),
    VitalSign("systolic_bp", "8480-6", "Systolic blood pressure", "Systolic BP", "mm[Hg]", "mmHg", 50, 260, False, 90, 180, "heart"),
    VitalSign("diastolic_bp", "8462-4", "Diastolic blood pressure", "Diastolic BP", "mm[Hg]", "mmHg", 30, 160, False, None, 110, "heart"),
    VitalSign("respiratory_rate", "9279-1", "Respiratory rate", "Respiratory rate", "/min", "/min", 4, 60, False, 8, 25, "lung"),
    VitalSign("oxygen_saturation", "59408-5", "Oxygen saturation in Arterial blood by Pulse oximetry", "SpO₂", "%", "%", 50, 100, False, 92, None, "lung"),
    VitalSign("body_temperature", "8310-5", "Body temperature", "Temperature", "Cel", "°C", 30, 45, True, 35.0, 38.0, "skin"),
    VitalSign("body_weight", "29463-7", "Body weight", "Weight", "kg", "kg", 0.5, 400, True, None, None, None),
    VitalSign("body_height", "8302-2", "Body height", "Height", "cm", "cm", 30, 250, True, None, None, None),
)
VITAL_BY_FIELD = {v.field: v for v in VITAL_SIGNS}
BLOOD_PRESSURE_PANEL = ("85354-9", "Blood pressure panel with all children optional")


def vital_alerts(values: dict[str, float]) -> list[dict[str, str]]:
    """Out-of-range vital signs that the twin highlights (decision support display only)."""
    alerts = []
    for vital in VITAL_SIGNS:
        value = values.get(vital.field)
        if value is None or vital.organ is None:
            continue
        if vital.alert_low is not None and value < vital.alert_low:
            alerts.append({"field": vital.field, "organ": vital.organ, "text": f"{vital.label} low ({value:g} {vital.unit_label})"})
        elif vital.alert_high is not None and value > vital.alert_high:
            alerts.append({"field": vital.field, "organ": vital.organ, "text": f"{vital.label} high ({value:g} {vital.unit_label})"})
    return alerts


def twin_payload() -> dict:
    """Everything the browser-side twin needs, emitted as a JSON data block (CSP-safe)."""
    return {
        "regions": {r.region: asdict(r) for r in BODY_REGIONS},
        "icd": {d.code: {"display": d.display, "region": d.region} for d in ICD_CATALOGUE},
        "icdRanges": [list(r) for r in ICD_RANGES],
        "vitals": [asdict(v) for v in VITAL_SIGNS],
    }
