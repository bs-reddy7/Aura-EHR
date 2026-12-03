"""Anatomy explorer catalogue: body systems and the parts the 3D model shows.

Descriptions are AURA's own short educational summaries (not copied from any atlas or
website). Each part links to the SNOMED CT body-site region used by the intake form and,
where relevant, to ICD-10-GM codes or categories from the curated catalogue. For an
educational prototype; not a clinical reference.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

from . import terminology as t


@dataclass(frozen=True)
class BodySystem:
    id: str
    label: str
    colour: str


SYSTEMS: tuple[BodySystem, ...] = (
    BodySystem("skeletal", "Skeletal", "#e2e8f0"),
    BodySystem("muscular", "Muscular", "#ef4444"),
    BodySystem("cardiovascular", "Cardiovascular", "#f43f5e"),
    BodySystem("respiratory", "Respiratory", "#f9a8d4"),
    BodySystem("nervous", "Nervous", "#facc15"),
    BodySystem("digestive", "Digestive", "#f59e0b"),
    BodySystem("urinary", "Urinary", "#a855f7"),
)
SYSTEM_IDS = {s.id for s in SYSTEMS}


@dataclass(frozen=True)
class Part:
    id: str          # matches userData.partId in static/js/anatomy-model.js
    name: str
    system: str
    region: str | None   # SNOMED CT region id from terminology.BODY_REGIONS
    icd: tuple[str, ...]
    description: str


PARTS: tuple[Part, ...] = (
    # ---- skeletal
    Part("skull", "Skull", "skeletal", "head", ("S02.0",), "Bony case of the head that protects the brain and carries the face. Its plates fuse during childhood."),
    Part("spine", "Vertebral column", "skeletal", "back", ("M54.5",), "Thirty-three stacked vertebrae that carry the body's weight, allow bending and twisting, and protect the spinal cord."),
    Part("ribcage", "Rib cage", "skeletal", "chest", ("S22.3",), "Twelve pairs of ribs joined to the spine; it shields the heart and lungs and widens with every breath."),
    Part("sternum", "Sternum", "skeletal", "chest", (), "Flat breastbone at the front of the chest where most ribs attach through cartilage."),
    Part("clavicle", "Clavicle", "skeletal", "shoulder", ("S42.0",), "Collarbone linking the shoulder blade to the sternum; one of the most frequently broken bones."),
    Part("pelvis_bone", "Pelvis", "skeletal", "pelvis", ("S32",), "Ring of bones that transfers the body's weight to the legs and protects the bladder and reproductive organs."),
    Part("humerus", "Humerus", "skeletal", "upper_arm", ("S42",), "Long bone of the upper arm, from the shoulder joint to the elbow."),
    Part("radius_ulna", "Radius and ulna", "skeletal", "forearm", ("S52.5",), "The two forearm bones; the radius turns around the ulna so the palm can face up or down."),
    Part("femur", "Femur", "skeletal", "thigh", ("S72.0",), "The longest and strongest bone of the body; its neck is a typical fracture site in older adults."),
    Part("tibia_fibula", "Tibia and fibula", "skeletal", "lower_leg", ("S82.1",), "The shin bone carries most of the weight; the thin fibula beside it anchors muscles and the ankle."),
    # ---- muscular
    Part("pectoralis", "Pectoralis major", "muscular", "chest", (), "Fan-shaped chest muscle that pulls the arm across the body and rotates it inward."),
    Part("rectus_abdominis", "Rectus abdominis", "muscular", "abdomen", (), "Paired vertical muscle of the front abdominal wall that bends the trunk forward; its tendinous bands form the “six-pack”."),
    Part("obliques", "External obliques", "muscular", "abdomen", (), "Side abdominal muscles that twist and bend the trunk and help hold the abdominal organs in place."),
    Part("deltoid", "Deltoid", "muscular", "shoulder", ("S43.0",), "Rounded shoulder muscle that lifts the arm away from the body."),
    Part("biceps", "Biceps brachii", "muscular", "upper_arm", (), "Front upper-arm muscle that bends the elbow and turns the palm upward."),
    Part("triceps", "Triceps brachii", "muscular", "upper_arm", (), "Back upper-arm muscle that straightens the elbow."),
    Part("forearm_muscles", "Forearm muscles", "muscular", "forearm", (), "Brachioradialis and the flexor group: they bend the elbow and control the wrist and fingers."),
    Part("trapezius", "Trapezius", "muscular", "neck", ("S13.4",), "Large diamond-shaped muscle of the upper back and neck that moves and steadies the shoulder blade."),
    Part("sternocleidomastoid", "Sternocleidomastoid", "muscular", "neck", (), "Neck muscle running from behind the ear to the sternum and clavicle; it turns and tilts the head."),
    Part("latissimus", "Latissimus dorsi", "muscular", "back", (), "Broad back muscle that pulls the arm down and backward, as in climbing or swimming."),
    Part("erector_spinae", "Erector spinae", "muscular", "back", ("M54.5",), "Columns of muscle along the spine that keep the back upright; often involved in low back pain."),
    Part("gluteus", "Gluteus maximus", "muscular", "pelvis", (), "The largest muscle of the body; it extends the hip when standing up, climbing and running."),
    Part("quadriceps", "Quadriceps femoris", "muscular", "thigh", ("S83.5",), "Four-headed front thigh muscle that straightens the knee and steadies the kneecap."),
    Part("hamstrings", "Hamstrings", "muscular", "thigh", (), "Back-of-thigh muscles that bend the knee and extend the hip; often strained when sprinting."),
    Part("gastrocnemius", "Gastrocnemius", "muscular", "lower_leg", (), "Two-headed calf muscle that points the foot down; it joins the Achilles tendon."),
    Part("tibialis_anterior", "Tibialis anterior", "muscular", "lower_leg", (), "Shin muscle that lifts the foot; when it is weak the foot drops while walking."),
    # ---- cardiovascular
    Part("heart", "Heart", "cardiovascular", "heart", ("I21.9", "I48.9"), "Four-chambered muscular pump that moves about five litres of blood per minute at rest."),
    Part("aorta", "Aorta", "cardiovascular", "chest", (), "The main artery: it leaves the heart, arches over it and runs down in front of the spine to the pelvis."),
    Part("carotid", "Common carotid arteries", "cardiovascular", "neck", ("I63.9",), "Neck arteries supplying the head and brain; narrowing or a clot can cause a stroke."),
    Part("arm_arteries", "Subclavian and brachial arteries", "cardiovascular", "upper_arm", (), "Arteries that carry blood into the arm; the brachial artery is where blood pressure is usually measured."),
    Part("femoral", "Iliac and femoral arteries", "cardiovascular", "thigh", (), "Large arteries of the pelvis and thigh; the groin is a common access point for catheter procedures."),
    Part("vena_cava", "Venae cavae", "cardiovascular", "chest", (), "The two largest veins, returning blood from the upper and lower body to the right side of the heart."),
    # ---- respiratory
    Part("lungs", "Lungs", "respiratory", "lung", ("J18.9", "J45.9"), "Paired spongy organs where oxygen enters the blood and carbon dioxide leaves it; the right lung has three lobes, the left two."),
    Part("trachea", "Trachea and bronchi", "respiratory", "chest", (), "Windpipe held open by C-shaped cartilage rings; it splits into the two main bronchi behind the sternum."),
    # ---- nervous
    Part("brain", "Brain", "nervous", "brain", ("S06.0", "I63.9", "G43.9"), "Control centre of the nervous system; it uses about a fifth of the body's oxygen."),
    Part("spinal_cord", "Spinal cord", "nervous", "back", (), "Bundle of nerve fibres inside the vertebral canal that links the brain with the rest of the body."),
    Part("arm_nerves", "Nerves of the arm", "nervous", "forearm", (), "Median, ulnar and radial nerves; squeezing the median nerve at the wrist causes carpal tunnel syndrome."),
    Part("sciatic", "Sciatic nerves", "nervous", "thigh", (), "The largest nerves of the body, running from the lower spine down the back of each leg; irritation causes sciatica."),
    # ---- digestive
    Part("esophagus", "Oesophagus", "digestive", "chest", (), "Muscular tube that moves swallowed food from the throat to the stomach."),
    Part("stomach", "Stomach", "digestive", "stomach", ("K25.9",), "Muscular sac that stores food and starts digesting protein with acid and enzymes."),
    Part("liver", "Liver", "digestive", "liver", ("K76.0",), "The largest internal organ; it processes nutrients, makes bile and clears drugs and toxins."),
    Part("intestines", "Small and large intestine", "digestive", "abdomen", (), "Several metres of bowel where nutrients and water are absorbed and stool is formed."),
    Part("appendix", "Appendix", "digestive", "appendix", ("K35.8",), "Small blind-ended tube at the start of the large intestine; its inflammation is appendicitis."),
    # ---- urinary
    Part("kidneys", "Kidneys", "urinary", "kidney", ("N20.0",), "Bean-shaped organs that filter about 180 litres of blood plasma a day and make urine."),
    Part("ureters", "Ureters", "urinary", "abdomen", ("N20.0",), "Thin muscular tubes that carry urine from each kidney down to the bladder."),
    Part("bladder", "Urinary bladder", "urinary", "pelvis", ("N39.0",), "Muscular reservoir that stores urine, typically up to 400–600 ml."),
)
PART_BY_ID = {p.id: p for p in PARTS}


def explorer_payload() -> dict:
    """JSON data block for static/js/explorer.js."""
    parts = []
    for p in PARTS:
        item = asdict(p)
        region = t.REGION_BY_ID.get(p.region) if p.region else None
        item["snomed"] = {"code": region.code, "display": region.display} if region else None
        item["icd"] = [
            {"code": code, "display": t.ICD_BY_CODE[code].display if code in t.ICD_BY_CODE else "ICD-10-GM category"}
            for code in p.icd
        ]
        parts.append(item)
    return {"systems": [asdict(s) for s in SYSTEMS], "parts": parts}
