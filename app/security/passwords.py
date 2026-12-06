"""Password policy and Argon2id hashing (argon2-cffi, Type.ID).

Policy (NIST SP 800-63B style): 15–256 characters after NFKC normalisation, any
characters including spaces, no composition rules. Rejected: common passwords (local
blocklist, no network), a single repeated unit, fewer than 5 distinct characters, or
containing the username, email local part or a name of 4+ characters.
"""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache
from pathlib import Path

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from flask import Flask, current_app

PASSWORD_MIN = 15
PASSWORD_MAX = 256
_BLOCKLIST = Path(__file__).resolve().parent / "data" / "common_passwords_15plus.txt"
_REPEATED_UNIT = re.compile(r"^(.+?)\1+$", re.DOTALL)


def normalize(password: str) -> str:
    return unicodedata.normalize("NFKC", password)


@lru_cache(maxsize=1)
def _common_passwords() -> frozenset[str]:
    return frozenset(_BLOCKLIST.read_text(encoding="utf-8").split("\n")) - {""}


def is_common(password: str) -> bool:
    return normalize(password).casefold() in _common_passwords()


def policy_errors(password: str, *, username: str = "", email: str = "", full_name: str = "") -> list[str]:
    pw = normalize(password or "")
    length = len(pw)
    if length < PASSWORD_MIN:
        return [f"Use at least {PASSWORD_MIN} characters."]
    if length > PASSWORD_MAX:
        return [f"Use at most {PASSWORD_MAX} characters."]
    errors = []
    folded = pw.casefold()
    if folded in _common_passwords():
        errors.append("This password appears in lists of commonly used passwords. Choose another.")
    if _REPEATED_UNIT.match(folded) or len(set(folded)) < 5:
        errors.append("Avoid repeated characters or patterns; use several unrelated words.")
    personal = {username.casefold(), email.split("@", 1)[0].casefold()}
    personal |= {part.casefold() for part in re.split(r"\s+", full_name or "") if len(part) >= 4}
    if any(p and len(p) >= 4 and p in folded for p in personal):
        errors.append("Do not include your name, username or email address in your password.")
    return errors


def make_hasher(app: Flask) -> PasswordHasher:
    return PasswordHasher(
        time_cost=app.config["ARGON2_TIME_COST"],
        memory_cost=app.config["ARGON2_MEMORY_COST"],
        parallelism=app.config["ARGON2_PARALLELISM"],
        type=Type.ID,
    )


def _hasher() -> PasswordHasher:
    return current_app.extensions["aura_hasher"]


def hash_password(password: str) -> str:
    return _hasher().hash(normalize(password))


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher().verify(password_hash, normalize(password))
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    try:
        return _hasher().check_needs_rehash(password_hash)
    except InvalidHashError:
        return False


def burn_equivalent_work(password: str) -> None:
    """Constant work for unknown accounts: verify against a dummy hash."""
    verify_password(current_app.extensions["aura_dummy_hash"], password)
