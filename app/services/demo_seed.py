"""Deterministic synthetic demonstration data (operator CLI: ``python -m app.cli seed-demo``).

Every patient and entry is written through the normal clinical write services
(records.create_patient / create_entry / change_entry), so seeded data receives the same
validation, owner binding, signed versions, audit events and checkpoints as data entered
in the browser. Rows are labelled ``provenance='curated-demo-v1'`` inside the signed payload.

All people and histories below are fictional. The command never deletes or overwrites
data and refuses to run twice for the same doctor.
"""
from __future__ import annotations

from sqlalchemy import select

from ..models import Patient, User, db
from . import records
from .accounts import normalize_username
from .integrity import canonical, sha256_hex

PATIENTS = [
    {
        'full_name': 'Amara Lindqvist-Obi', 'date_of_birth': '1958-04-12',
        'entries': [
            ('problem', '2015-02-03', {'condition_name': 'Essential hypertension', 'condition_status': 'chronic',
                                       'condition_notes': 'Home blood pressure monitoring advised.'}),
            ('problem', '2019-08-21', {'condition_name': 'Type 2 diabetes mellitus', 'condition_status': 'active',
                                       'condition_notes': 'Diet and exercise counselling provided.'}),
            ('medication', '2015-02-03', {'medication_name': 'Lisinopril', 'dosage': '10 mg', 'frequency': 'Once daily',
                                          'medication_status': 'active'}),
            ('medication', '2019-08-21', {'medication_name': 'Metformin', 'dosage': '500 mg', 'frequency': 'Twice daily',
                                          'medication_status': 'active'}),
            ('allergy', '2001-06-14', {'substance': 'Penicillin', 'reaction': 'Urticaria and facial swelling',
                                       'severity': 'severe', 'allergy_active': True}),
            ('vital', '2026-05-11', {'systolic_bp': 148, 'diastolic_bp': 92, 'heart_rate': 78, 'temperature_c': '36.7',
                                     'weight_kg': '84.2', 'height_cm': '165.0', 'oxygen_saturation': 97}),
            ('vital', '2026-08-19', {'systolic_bp': 139, 'diastolic_bp': 88, 'heart_rate': 74, 'weight_kg': '82.9',
                                     'oxygen_saturation': 98}),
            ('vital', '2026-11-18', {'systolic_bp': 131, 'diastolic_bp': 84, 'heart_rate': 72, 'weight_kg': '81.6',
                                     'oxygen_saturation': 98}),
            ('encounter', '2026-11-18', {'encounter_reason': 'Diabetes and blood pressure review',
                                         'observations': 'Feels well. No hypoglycaemic episodes reported.',
                                         'documentation': 'Blood pressure improving on current therapy. '
                                                          'Metformin dose increased. Review in three months.'}),
            ('note', '2026-11-18', {'note_title': 'Medication review',
                                    'note_body': 'Adherence good.\nDiscussed foot care and annual eye screening.'}),
        ],
        # (entry index, changes) applied after creation to demonstrate version history
        'updates': [(3, {'dosage': '1000 mg'})],
    },
    {
        'full_name': 'Tomas Varga-Ellison', 'date_of_birth': '1985-09-30',
        'entries': [
            ('problem', '1998-03-17', {'condition_name': 'Asthma', 'condition_status': 'chronic', 'condition_notes': None}),
            ('medication', '2020-01-09', {'medication_name': 'Salbutamol inhaler', 'dosage': '100 micrograms per puff',
                                          'frequency': 'As needed', 'medication_status': 'active'}),
            ('allergy', '1990-07-02', {'substance': 'Peanuts', 'reaction': 'Anaphylaxis',
                                       'severity': 'life_threatening', 'allergy_active': True}),
            ('vital', '2026-10-02', {'heart_rate': 88, 'temperature_c': '37.9', 'oxygen_saturation': 95}),
            ('encounter', '2026-10-02', {'encounter_reason': 'Wheeze after viral infection',
                                         'observations': 'Mild expiratory wheeze, speaking full sentences.',
                                         'documentation': 'Inhaler technique reviewed. Safety-net advice given.'}),
        ],
        'updates': [],
    },
    {
        'full_name': 'Lena Marquez-Holt', 'date_of_birth': '1992-01-22',
        'entries': [
            ('allergy', '2012-05-30', {'substance': 'Latex', 'reaction': 'Contact dermatitis',
                                       'severity': 'mild', 'allergy_active': False}),
            ('vital', '2026-09-14', {'systolic_bp': 116, 'diastolic_bp': 74, 'heart_rate': 64, 'weight_kg': '61.0',
                                     'height_cm': '170.5'}),
            ('note', '2026-09-14', {'note_title': 'Annual check-up', 'note_body': 'No active concerns. Routine advice given.'}),
        ],
        'updates': [],
    },
    {
        'full_name': 'Henrik Solberg-Ade', 'date_of_birth': '1947-11-03',
        'entries': [
            ('problem', '2018-12-01', {'condition_name': 'Atrial fibrillation', 'condition_status': 'chronic',
                                       'condition_notes': 'Rate controlled.'}),
            ('problem', '2021-04-15', {'condition_name': 'Chronic kidney disease, stage 3', 'condition_status': 'active',
                                       'condition_notes': None}),
            ('medication', '2018-12-01', {'medication_name': 'Apixaban', 'dosage': '5 mg', 'frequency': 'Twice daily',
                                          'medication_status': 'active'}),
            ('allergy', '1975-01-01', {'substance': 'Sulfonamides', 'reaction': 'Rash',
                                       'severity': 'moderate', 'allergy_active': True}),
            ('vital', '2026-07-07', {'systolic_bp': 128, 'diastolic_bp': 76, 'heart_rate': 82, 'oxygen_saturation': 96}),
            ('encounter', '2026-07-07', {'encounter_reason': 'Anticoagulation review', 'observations': None,
                                         'documentation': 'No bleeding. Renal function stable. Continue apixaban.'}),
            ('note', '2026-07-08', {'note_title': 'Entered in error', 'note_body': 'Duplicate note; deleted.'}),
        ],
        # 'delete' demonstrates a signed tombstone
        'updates': [(6, 'delete')],
    },
    {
        'full_name': 'Priya Natarajan-Cole', 'date_of_birth': '2015-06-18',
        'entries': [
            ('problem', '2026-03-02', {'condition_name': 'Acute otitis media', 'condition_status': 'resolved',
                                       'condition_notes': 'Resolved after treatment.'}),
            ('medication', '2026-03-02', {'medication_name': 'Amoxicillin', 'dosage': '250 mg', 'frequency': 'Three times daily',
                                          'medication_status': 'completed'}),
            ('vital', '2026-03-02', {'heart_rate': 102, 'temperature_c': '38.4', 'weight_kg': '33.5', 'height_cm': '138.0'}),
        ],
        'updates': [],
    },
]


class SeedError(RuntimeError):
    pass


# SHA-256 of the canonical encoding of PATIENTS. Changing the dataset requires updating this
# pin deliberately (tests/test_m5_intelligence.py checks it). Seeded versions carry a signed
# marker {dataset: DATASET_SHA256, item: "p<i>" / "p<i>.e<j>"}; external-inference eligibility
# (services/ai/eligibility.py) requires that marker and content identical to the pinned item.
DATASET_SHA256 = 'c44b0be093a1a394c911051e41b8db7cadc4243210f561057682c2709869dc05'


def dataset_digest() -> str:
    return sha256_hex(canonical(PATIENTS))


def seed_demo(username: str) -> dict:
    """Seed the demo population for an existing, confirmed doctor. Returns counts."""
    user = db.session.execute(select(User).where(User.username == normalize_username(username or ''))).scalar_one_or_none()
    if user is None or not user.email_confirmed_at:
        raise SeedError('No confirmed doctor account with that username.')
    owner = user.public_id
    existing = db.session.execute(select(Patient.id).where(
        Patient.owner_id == user.id, Patient.provenance == records.DEMO_PROVENANCE).limit(1)).first()
    db.session.rollback()
    if existing:
        raise SeedError('Demonstration data already exists for this doctor; nothing was changed.')
    if dataset_digest() != DATASET_SHA256:
        raise SeedError('The curated dataset does not match its pinned digest; refusing to seed.')
    counts = {'patients': 0, 'entries': 0, 'updates': 0}
    with records.operator_seed_context():
        for p_index, item in enumerate(PATIENTS):
            patient_id = records.create_patient(owner, full_name=item['full_name'], date_of_birth=item['date_of_birth'],
                                                curated={'dataset': DATASET_SHA256, 'item': f'p{p_index}'})
            counts['patients'] += 1
            created = []
            for e_index, (entry_type, day, values) in enumerate(item['entries']):
                values = {k: v for k, v in values.items()}
                marker = {'dataset': DATASET_SHA256, 'item': f'p{p_index}.e{e_index}'}
                entry_id = records.create_entry(owner, patient_id, entry_type, effective_date=day, values=values,
                                                curated=marker)
                created.append((entry_id, entry_type, day, values, marker))
                counts['entries'] += 1
            for index, change in item['updates']:
                entry_id, entry_type, day, values, marker = created[index]
                if change == 'delete':
                    ok = records.change_entry(owner, patient_id, entry_id, 1, delete=True, curated=marker)
                else:
                    ok = records.change_entry(owner, patient_id, entry_id, 1, effective_date=day,
                                              values={**values, **change}, curated=marker)
                if not ok:  # pragma: no cover - defensive; the entry was just created
                    raise SeedError('Seeding update was refused.')
                counts['updates'] += 1
    return counts
