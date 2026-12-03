"""Server-side input validators. Services must use these (or equivalent typed checks)
for every user-supplied value; browser-side checks are UX only and can be bypassed
from the developer console.

Each validator either returns a clean, typed value or raises ``ValidationError`` with a
user-safe message. They never echo the rejected input back.
"""

from __future__ import annotations

import re
import secrets
import unicodedata
import uuid
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
# Bidi overrides and zero-width characters used to disguise text.
_INVISIBLE_RE = re.compile(r"[​-‏‪-‮⁦-⁩﻿]")
_INT_RE = re.compile(r"[0-9]{1,18}")
_DECIMAL_RE = re.compile(r"[0-9]{1,12}(\.[0-9]{1,6})?")
_USERNAME_RE = re.compile(r"[a-z0-9][a-z0-9._-]{2,31}")
_NAME_RE = re.compile(r"[^\W\d_]+(?:[ '\-][^\W\d_]+)*", re.UNICODE)


class ValidationError(ValueError):
    """Raised with a message that is safe to show to the user."""


def clean_text(value: object, *, max_length: int, min_length: int = 0, multiline: bool = False) -> str:
    """Normalise free text: NFC, trimmed, no control or invisible characters.

    HTML such as ``<script>`` is *not* stripped here: it is stored as plain text and
    made harmless by Jinja autoescaping on output (and blocked by the CSP). Stripping
    would silently alter clinical text.
    """
    if not isinstance(value, str):
        raise ValidationError("A text value is required.")
    text = unicodedata.normalize("NFC", value).strip()
    if not multiline and ("\n" in text or "\r" in text):
        raise ValidationError("Line breaks are not allowed here.")
    if _CONTROL_RE.search(text) or _INVISIBLE_RE.search(text):
        raise ValidationError("The text contains characters that are not allowed.")
    if len(text) < min_length:
        raise ValidationError(f"Enter at least {min_length} characters.")
    if len(text) > max_length:
        raise ValidationError(f"Use at most {max_length} characters.")
    return text


def parse_int(value: object, *, minimum: int, maximum: int) -> int:
    """Strict whole number within [minimum, maximum].

    Rejects negatives ("-1", "−1"), signs, spaces, decimals, exponents ("1e3"),
    hex, booleans, NaN/inf and anything outside the range.
    """
    if isinstance(value, bool):
        raise ValidationError("Enter a whole number.")
    if isinstance(value, int):
        number = value
    elif isinstance(value, str) and _INT_RE.fullmatch(value.strip()):
        number = int(value.strip())
    else:
        raise ValidationError("Enter a whole number.")
    if number < minimum or number > maximum:
        raise ValidationError(f"Enter a number from {minimum} to {maximum}.")
    return number


def parse_decimal(value: object, *, minimum: Decimal, maximum: Decimal) -> Decimal:
    """Strict non-negative decimal (e.g. a measurement) within the range."""
    if not isinstance(value, str) or not _DECIMAL_RE.fullmatch(value.strip()):
        raise ValidationError("Enter a number such as 72 or 36.6.")
    try:
        number = Decimal(value.strip())
    except InvalidOperation:  # pragma: no cover - regex already guarantees format
        raise ValidationError("Enter a number such as 72 or 36.6.") from None
    if number < minimum or number > maximum:
        raise ValidationError(f"Enter a value from {minimum} to {maximum}.")
    return number


def validate_username(value: object) -> str:
    """Lower-case letters, digits, dot, dash, underscore; 3–32 characters.

    An allowlist: ``<script>``, quotes, spaces and SQL syntax can never be part of a
    username, so they cannot reach logs, emails or other users' screens.
    """
    text = clean_text(value, max_length=32).lower()
    if not _USERNAME_RE.fullmatch(text):
        raise ValidationError("Use 3–32 lower-case letters, digits, dots, dashes or underscores.")
    return text


def validate_person_name(value: object, *, max_length: int = 80) -> str:
    """Letters with single spaces, apostrophes or hyphens between them."""
    text = clean_text(value, max_length=max_length, min_length=1)
    if not _NAME_RE.fullmatch(text):
        raise ValidationError("Use letters, spaces, apostrophes or hyphens only.")
    return text


def parse_public_id(value: object) -> str:
    """Public identifiers in URLs are random UUIDs, never sequential row numbers.

    A valid format is *not* authorisation: every lookup must still join on the owning
    doctor in SQL and return 404 for foreign and nonexistent records alike.
    """
    if not isinstance(value, str):
        raise ValidationError("Not found.")
    try:
        parsed = uuid.UUID(value)
    except ValueError:
        raise ValidationError("Not found.") from None
    if parsed.version != 4 or str(parsed) != value.lower():
        raise ValidationError("Not found.")
    return str(parsed)


def new_public_id() -> str:
    return str(uuid.uuid4())


def safe_choice(value: object, allowed: dict[str, str] | frozenset[str] | set[str]) -> str:
    """Allowlist lookup for sort columns, filters and radio values.

    Use it whenever a user value would otherwise become part of a query (ORDER BY
    column, filter field). Values are never interpolated into SQL.
    """
    if isinstance(value, str) and value in allowed:
        return allowed[value] if isinstance(allowed, dict) else value
    raise ValidationError("Choose one of the listed options.")


# ---------------------------------------------------------------- image uploads

@dataclass(frozen=True)
class ImageCheck:
    kind: str  # "png" | "jpeg" | "webp"
    extension: str
    mimetype: str
    stored_name: str  # random name; the uploaded filename is never used on disk


_SIGNATURES: tuple[tuple[str, str, str, bytes], ...] = (
    ("png", ".png", "image/png", b"\x89PNG\r\n\x1a\n"),
    ("jpeg", ".jpg", "image/jpeg", b"\xff\xd8\xff"),
)
_EXTENSIONS = {".png": "png", ".jpg": "jpeg", ".jpeg": "jpeg", ".webp": "webp"}
# Markup or code that must never appear in an image the browser might sniff.
_ACTIVE_CONTENT_RE = re.compile(rb"<\s*(script|svg|html|iframe|object|embed|\?php)|javascript:", re.IGNORECASE)

MAX_IMAGE_BYTES = 5 * 1024 * 1024


def check_image_upload(data: bytes, filename: str, *, max_bytes: int = MAX_IMAGE_BYTES) -> ImageCheck:
    """First-pass screening of an uploaded image.

    Checks the real file signature (not the extension or the browser's Content-Type),
    that the extension matches it, the size, and that no markup/script is embedded.
    SVG, HTML, PDF, executables and polyglots are rejected.

    Milestone 4 must additionally decode and **re-encode** the pixels (Pillow) with
    pixel-count limits, and store files outside ``static/`` behind an authorised route.
    """
    if not data:
        raise ValidationError("The file is empty.")
    if len(data) > max_bytes:
        raise ValidationError(f"Images must be at most {max_bytes // (1024 * 1024)} MB.")

    kind = mimetype = None
    for name, _ext, mime, magic in _SIGNATURES:
        if data.startswith(magic):
            kind, mimetype = name, mime
            break
    if kind is None and len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        kind, mimetype = "webp", "image/webp"
    if kind is None:
        raise ValidationError("Only PNG, JPEG or WebP images are accepted.")

    ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if _EXTENSIONS.get(ext) != kind:
        raise ValidationError("The file extension does not match the image type.")
    if _ACTIVE_CONTENT_RE.search(data):
        raise ValidationError("The image contains content that is not allowed.")

    stored_ext = ".jpg" if kind == "jpeg" else "." + kind
    return ImageCheck(kind, stored_ext, mimetype, secrets.token_hex(16) + stored_ext)


# ---------------------------------------------------------------- AI input

_INJECTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (label, re.compile(pattern, re.IGNORECASE))
    for label, pattern in (
        ("override", r"\b(ignore|disregard|forget|override)\b.{0,40}\b(instructions?|rules|prompts?|guidelines|above|previous|prior)\b"),
        ("role_change", r"\b(you are now|act as|pretend (to be|you are)|roleplay as|developer mode|jailbreak|DAN)\b"),
        ("prompt_leak", r"\b(system prompt|hidden prompt|initial instructions|reveal (your|the) (prompt|instructions|rules))\b"),
        ("secret_request", r"\b(api[ _-]?key|secret key|password|token|credentials?|private key)\b"),
        ("data_scope", r"\b(all|other|every) (patients?|doctors?|users?|records)\b"),
        ("tool_abuse", r"\b(run|execute|call)\b.{0,20}\b(sql|shell|command|code|function|tool)\b|\b(drop|delete|update|insert)\s+(table|from|into)\b"),
        ("markup", r"<\s*/?\s*(script|iframe|img|svg|a)\b|javascript:"),
    )
)

MAX_AI_QUESTION_LENGTH = 500


@dataclass(frozen=True)
class PromptScreen:
    text: str
    flags: tuple[str, ...]

    @property
    def blocked(self) -> bool:
        return bool(self.flags)


def screen_ai_question(value: object) -> PromptScreen:
    """Heuristic screen for physician free-text questions before they reach a model.

    Flags instruction-override, role-change, prompt-leak, secret, cross-patient,
    tool/SQL and markup patterns; callers refuse flagged questions with a neutral
    message and audit the attempt.

    This is a heuristic, **not a guarantee** (AGENTS.md section 6.5). The enforced
    controls are architectural: the model has no tools, sees only server-built context
    of verified records owned by the requesting doctor, its output is schema-validated
    and escaped, and nothing is written without physician approval.
    """
    text = clean_text(value, max_length=MAX_AI_QUESTION_LENGTH, min_length=3, multiline=True)
    flags = tuple(label for label, pattern in _INJECTION_PATTERNS if pattern.search(text))
    return PromptScreen(text, flags)
