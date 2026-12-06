"""Team members shown in the "Seven minds. One vision." gallery on the About AURA page.

THIS IS THE FILE TO EDIT to change the team section. Each entry has:

* ``name``, ``role``    shown on the panel.
* ``summary``           the member's contribution, as supplied by the team.
* ``details``           the same contribution areas as a list (shown when the panel is opened).
* ``portrait``          file name of a photo in ``app/static/team/`` (or ``None`` for the
                        abstract placeholder with the member's initials). Use a consented,
                        portrait-orientation photo without EXIF location data.
* ``focus``             where the face is in the photo, as ``(x, y)`` percentages rounded to a
                        multiple of 5 (for example ``(50, 30)``). It sets the crop
                        (``object-position``) through ``data-focus-x``/``data-focus-y`` and
                        matching CSS rules, so the Content Security Policy needs no inline style.
* ``placeholder``       ``True`` only for an entry whose details are not known yet; the page
                        then labels it "Profile pending".

Nothing here may be invented: contributions are exactly what the team supplied.
"""

from __future__ import annotations

from typing import TypedDict


class TeamMember(TypedDict):
    name: str
    role: str
    summary: str
    details: tuple[str, ...]
    portrait: str | None
    focus: tuple[int, int]
    placeholder: bool


# One entry per member, in display order (supplied by the project lead, 6 Dec 2026).
TEAM: tuple[TeamMember, ...] = (
    {
        "name": "Bethi Sriram Reddy",
        "role": "Project Lead & System Architect",
        "summary": "System architecture, backend engineering, database design, cryptographic integrity, "
                   "AI integration and overall development.",
        "details": ("System architecture", "Backend engineering", "Database design", "Cryptographic integrity",
                    "AI integration", "Overall development"),
        "portrait": "ram.jpeg",
        "focus": (30, 35),
        "placeholder": False,
    },
    {
        "name": "Ani Gabrielyan",
        "role": "UI/UX & Frontend",
        "summary": "Public website, visual design, animations and responsive user experience.",
        "details": ("Public website", "Visual design", "Animations", "Responsive user experience"),
        "portrait": "ani.jpeg",
        "focus": (50, 40),
        "placeholder": False,
    },
    {
        "name": "Mehboob Zafar Azeemi",
        "role": "Authentication & User Management",
        "summary": "Registration, authentication, email verification and password recovery workflows.",
        "details": ("Registration", "Authentication", "Email verification", "Password recovery workflows"),
        "portrait": None,  # photo not supplied yet (expected: member-03.jpg in app/static/team/)
        "focus": (50, 30),
        "placeholder": False,
    },
    {
        "name": "Nengu Raihanat-Oul-Aminat",
        "role": "Clinical Information Management",
        "summary": "Patient management, clinical documentation and CRUD workflows.",
        "details": ("Patient management", "Clinical documentation", "CRUD workflows"),
        "portrait": "raina.jpeg",
        "focus": (60, 45),
        "placeholder": False,
    },
    {
        "name": "Bashar Maximous",
        "role": "AI & Security Systems",
        "summary": "Intelligence and Sentinel design, AI workflows and integrity verification.",
        "details": ("Intelligence and Sentinel design", "AI workflows", "Integrity verification"),
        "portrait": "beshar.jpeg",
        "focus": (15, 45),
        "placeholder": False,
    },
    {
        "name": "Alessia Cadamuro",
        "role": "Clinical Visualization & Imaging",
        "summary": "Clinical dashboard, vital charts, timelines and medical imaging.",
        "details": ("Clinical dashboard", "Vital charts", "Timelines", "Medical imaging"),
        "portrait": "alessia.jpeg",
        "focus": (50, 25),
        "placeholder": False,
    },
    {
        "name": "Parth Hiwakar",
        "role": "Quality Assurance & Usability",
        "summary": "Functional testing, SUS evaluation and project documentation.",
        "details": ("Functional testing", "SUS evaluation", "Project documentation"),
        "portrait": "parth.jpeg",
        "focus": (35, 40),
        "placeholder": False,
    },
)


def monogram(name: str) -> str:
    """Up to two initials for the portrait fallback ("Team member 01" -> "01")."""
    words = name.split()
    if words and words[-1].isdigit():
        return words[-1]
    return "".join(word[0] for word in words[:2]).upper() or "?"
