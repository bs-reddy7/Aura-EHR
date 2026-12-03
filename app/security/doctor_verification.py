"""Doctor verification: only verified physicians can ever sign in.

Registration is no longer "anyone with an email address". Every account goes through:

    pending_email ──(email confirmed)──▶ pending_verification ──(operator approves)──▶ active
                                                        └──(operator rejects)──▶ rejected
    active ──(operator suspends)──▶ suspended ──(operator reinstates)──▶ active

* Sign-in is allowed **only** in ``active`` (deny by default for every other state,
  including unknown values).
* Approval, rejection, suspension and reinstatement are **operator-only** (CLI, AGENTS.md
  section 2.6). There is no web route that can approve an account, so a user can never
  approve themselves.
* At registration the doctor declares their medical chamber (Landesärztekammer, where
  every licensed physician in Germany is a member) and their LANR (lebenslange
  Arztnummer, assigned by the Kassenärztliche Vereinigung). The LANR must be structurally
  valid (9 digits, KBV check digit). This only rejects typos and invented numbers; it
  does **not** prove identity, and there is no public register to look a LANR up. The
  operator confirms identity and licence before approving (licence certificate or
  physician ID, confirmation from the chamber, or the electronic health professional
  card). Doctors without a LANR (e.g. hospital-only or licensed abroad) use "other".
* Demo licence: a single fixed fake number (``DEMO_LICENCE_NUMBER``) is accepted only
  when ``AURA_DEMO_LICENCE_ENABLED`` is on (development config). The assessment config
  refuses to start with it enabled, and a demo claim still needs operator approval: it
  skips the format check, never the approval.

The licence number is personal data: it is used only for verification, never sent to
AI, and shown masked (``mask_licence``) everywhere except the operator's review.

Milestone 2 integration (lead): store ``account_status`` and the licence claim in the
signed ``users`` row (auth MAC), call ``require_transition`` for every change, audit each
transition, and make the session check use ``can_sign_in``.
"""

from __future__ import annotations

import enum
import re
from dataclasses import dataclass

from .validators import ValidationError

# The 17 German state medical chambers (Landesärztekammern) plus manual review for
# licences issued elsewhere.
LICENSING_AUTHORITIES: dict[str, str] = {
    "baden-wuerttemberg": "Landesärztekammer Baden-Württemberg",
    "bayern": "Bayerische Landesärztekammer",
    "berlin": "Ärztekammer Berlin",
    "brandenburg": "Landesärztekammer Brandenburg",
    "bremen": "Ärztekammer Bremen",
    "hamburg": "Ärztekammer Hamburg",
    "hessen": "Landesärztekammer Hessen",
    "mecklenburg-vorpommern": "Ärztekammer Mecklenburg-Vorpommern",
    "niedersachsen": "Ärztekammer Niedersachsen",
    "nordrhein": "Ärztekammer Nordrhein",
    "rheinland-pfalz": "Landesärztekammer Rheinland-Pfalz",
    "saarland": "Ärztekammer des Saarlandes",
    "sachsen": "Sächsische Landesärztekammer",
    "sachsen-anhalt": "Ärztekammer Sachsen-Anhalt",
    "schleswig-holstein": "Ärztekammer Schleswig-Holstein",
    "thueringen": "Landesärztekammer Thüringen",
    "westfalen-lippe": "Ärztekammer Westfalen-Lippe",
    "other": "Other / no LANR (e.g. licensed abroad) — manual review",
}

# Development-only demo licence (see module docstring). Not a real LANR format, so it can
# never collide with a real physician's number.
DEMO_AUTHORITY = "demo"
DEMO_AUTHORITY_LABEL = "Demo licence — development only"
DEMO_LICENCE_NUMBER = "AURA-DEMO-0001"

_LANR_RE = re.compile(r"[0-9]{9}")
_OTHER_LICENCE_RE = re.compile(r"[A-Z0-9](?:[A-Z0-9/-]{2,28})[A-Z0-9]")
# Placeholder prefixes used in German billing when no individual LANR exists.
_LANR_PLACEHOLDER_PREFIXES = ("999999", "555555", "000000")


def lanr_check_digit(first_six: str) -> int:
    """KBV algorithm: digits 1–6 weighted 4, 9, 4, 9, 4, 9; check = (10 - sum % 10) % 10."""
    total = sum(int(d) * w for d, w in zip(first_six, (4, 9, 4, 9, 4, 9)))
    return (10 - total % 10) % 10


def validate_lanr(value: object) -> str:
    if not isinstance(value, str):
        raise ValidationError("Enter your 9-digit LANR.")
    number = re.sub(r"[\s-]", "", value)
    if not _LANR_RE.fullmatch(number):
        raise ValidationError("Enter your 9-digit LANR.")
    if number.startswith(_LANR_PLACEHOLDER_PREFIXES):
        raise ValidationError("Placeholder numbers cannot be used. Enter your personal LANR.")
    if lanr_check_digit(number[:6]) != int(number[6]):
        raise ValidationError("This LANR is not valid. Check the number and try again.")
    return number


@dataclass(frozen=True)
class LicenceClaim:
    authority: str
    number: str
    # Always True: a format check is never treated as proof of identity.
    requires_operator_review: bool = True
    # True only for the development demo licence; M2 should store and display it.
    is_demo: bool = False


def validate_licence(authority: object, number: object, *, allow_demo: bool = False) -> LicenceClaim:
    if allow_demo and authority == DEMO_AUTHORITY:
        cleaned = re.sub(r"\s", "", number).upper() if isinstance(number, str) else None
        if cleaned != DEMO_LICENCE_NUMBER:
            raise ValidationError(f"The demo licence number is {DEMO_LICENCE_NUMBER}.")
        return LicenceClaim(DEMO_AUTHORITY, DEMO_LICENCE_NUMBER, is_demo=True)
    if not isinstance(authority, str) or authority not in LICENSING_AUTHORITIES:
        raise ValidationError("Choose your medical chamber.")
    if authority == "other":
        if not isinstance(number, str):
            raise ValidationError("Enter your licence number.")
        cleaned = re.sub(r"\s", "", number).upper()
        if not _OTHER_LICENCE_RE.fullmatch(cleaned):
            raise ValidationError("Use 4–30 letters, digits, dashes or slashes.")
        if cleaned == DEMO_LICENCE_NUMBER:
            raise ValidationError("The demo licence is not accepted here.")
        return LicenceClaim(authority, cleaned)
    return LicenceClaim(authority, validate_lanr(number))


def mask_licence(number: str) -> str:
    """Show only the last three characters, e.g. '••••••601'."""
    if len(number) <= 3:
        return "•" * len(number)
    return "•" * (len(number) - 3) + number[-3:]


# ---------------------------------------------------------------- account status


class AccountStatus(str, enum.Enum):
    PENDING_EMAIL = "pending_email"
    PENDING_VERIFICATION = "pending_verification"
    ACTIVE = "active"
    REJECTED = "rejected"
    SUSPENDED = "suspended"


class Actor(str, enum.Enum):
    SYSTEM = "system"      # e.g. consuming a valid email-confirmation token
    OPERATOR = "operator"  # CLI only; never reachable from a web request


ALLOWED_TRANSITIONS: dict[tuple[AccountStatus, AccountStatus], Actor] = {
    (AccountStatus.PENDING_EMAIL, AccountStatus.PENDING_VERIFICATION): Actor.SYSTEM,
    (AccountStatus.PENDING_VERIFICATION, AccountStatus.ACTIVE): Actor.OPERATOR,
    (AccountStatus.PENDING_VERIFICATION, AccountStatus.REJECTED): Actor.OPERATOR,
    (AccountStatus.ACTIVE, AccountStatus.SUSPENDED): Actor.OPERATOR,
    (AccountStatus.SUSPENDED, AccountStatus.ACTIVE): Actor.OPERATOR,
}


class TransitionError(PermissionError):
    pass


def require_transition(current: AccountStatus, new: AccountStatus, actor: Actor) -> None:
    """Raise unless ``actor`` may move an account from ``current`` to ``new``."""
    required = ALLOWED_TRANSITIONS.get((AccountStatus(current), AccountStatus(new)))
    if required is None:
        raise TransitionError(f"Transition {current} -> {new} is not allowed.")
    if Actor(actor) is not required:
        raise TransitionError(f"Transition {current} -> {new} requires the {required.value} actor.")


def can_sign_in(status: object) -> bool:
    """Deny by default: only verified, active doctors may sign in."""
    try:
        return AccountStatus(status) is AccountStatus.ACTIVE
    except ValueError:
        return False


# Shown only after a correct password, so it does not reveal whether a username exists.
SIGN_IN_MESSAGES: dict[AccountStatus, str] = {
    AccountStatus.PENDING_EMAIL: "Confirm your email address first. Check your inbox for the link.",
    AccountStatus.PENDING_VERIFICATION: "Your medical licence is being verified. You can sign in once it is approved.",
    AccountStatus.REJECTED: "Your licence could not be verified, so this account cannot be used.",
    AccountStatus.SUSPENDED: "This account is suspended. Contact the operator.",
}


def sign_in_denial_message(status: object) -> str | None:
    if can_sign_in(status):
        return None
    try:
        return SIGN_IN_MESSAGES[AccountStatus(status)]
    except (ValueError, KeyError):
        return "This account cannot be used."
