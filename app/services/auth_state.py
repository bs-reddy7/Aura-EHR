"""Integrity of authentication state (users, server-side sessions, auth tokens).

Each row carries ``state_version`` and ``row_mac = HMAC(session_key, domain, payload)``.
Every signed change is recorded in the audit chain with ``(version_no, sha256(row_mac))``.

A row is trusted only if
  1. its MAC verifies (detects modification and forged inserts), AND
  2. ``(state_version, sha256(row_mac))`` equals the expected state held in memory, which
     is rebuilt from the fully verified audit chain + checkpoints (detects replay of an
     older, validly signed row, e.g. an old password hash or an un-revoked session).
Deletion is detected by reconciliation (app/services/verification.py).
"""

from __future__ import annotations

from ..models import AuthToken, User, UserSession
from ..security.keys import KeyRing
from .integrity import DOMAIN_SESSION, DOMAIN_TOKEN, DOMAIN_USER, mac, sha256_hex, verify_mac

USER, SESSION, TOKEN = "user", "session", "auth_token"


class AuthIntegrityError(RuntimeError):
    def __init__(self, target_type: str, public_id: str, code: str):
        super().__init__(f"{target_type} {public_id}: {code}")
        self.target_type = target_type
        self.public_id = public_id
        self.code = code


def user_payload(u: User) -> dict:
    return {
        "public_id": u.public_id,
        "username": u.username,
        "email": u.email,
        "full_name": u.full_name,
        "specialty": u.specialty,
        "password_hash": u.password_hash,
        "email_confirmed_at": u.email_confirmed_at,
        "credential_version": u.credential_version,
        "state_version": u.state_version,
        "created_at": u.created_at,
    }


def session_payload(s: UserSession, user_public_id: str) -> dict:
    return {
        "public_id": s.public_id,
        "user_public_id": user_public_id,
        "token_digest": s.token_digest,
        "credential_version": s.credential_version,
        "created_at": s.created_at,
        "last_seen_at": s.last_seen_at,
        "idle_expires_at": s.idle_expires_at,
        "absolute_expires_at": s.absolute_expires_at,
        "revoked_at": s.revoked_at,
        "revoke_reason": s.revoke_reason,
        "state_version": s.state_version,
    }


def token_payload(t: AuthToken, user_public_id: str) -> dict:
    return {
        "public_id": t.public_id,
        "user_public_id": user_public_id,
        "purpose": t.purpose,
        "token_digest": t.token_digest,
        "credential_version": t.credential_version,
        "created_at": t.created_at,
        "expires_at": t.expires_at,
        "consumed_at": t.consumed_at,
        "superseded_at": t.superseded_at,
        "state_version": t.state_version,
    }


def sign_user(keys: KeyRing, u: User) -> None:
    u.row_mac = mac(keys.session, DOMAIN_USER, user_payload(u))


def sign_session(keys: KeyRing, s: UserSession, user_public_id: str) -> None:
    s.row_mac = mac(keys.session, DOMAIN_SESSION, session_payload(s, user_public_id))


def sign_token(keys: KeyRing, t: AuthToken, user_public_id: str) -> None:
    t.row_mac = mac(keys.session, DOMAIN_TOKEN, token_payload(t, user_public_id))


def state_of(row) -> tuple[int, str]:
    return (row.state_version, sha256_hex(row.row_mac))


def user_mac_valid(keys: KeyRing, u: User) -> bool:
    return verify_mac(keys.session, DOMAIN_USER, user_payload(u), u.row_mac)


def session_mac_valid(keys: KeyRing, s: UserSession, user_public_id: str) -> bool:
    return verify_mac(keys.session, DOMAIN_SESSION, session_payload(s, user_public_id), s.row_mac)


def token_mac_valid(keys: KeyRing, t: AuthToken, user_public_id: str) -> bool:
    return verify_mac(keys.session, DOMAIN_TOKEN, token_payload(t, user_public_id), t.row_mac)


def _check_expected(expected: dict, target_type: str, row) -> None:
    want = expected.get((target_type, row.public_id))
    if want is None:
        raise AuthIntegrityError(target_type, row.public_id, "not_in_audit_state")
    if want != state_of(row):
        raise AuthIntegrityError(target_type, row.public_id, "stale_or_replayed_state")


def check_user(keys: KeyRing, expected: dict, u: User) -> None:
    if not user_mac_valid(keys, u):
        raise AuthIntegrityError(USER, u.public_id, "mac_invalid")
    _check_expected(expected, USER, u)


def check_session(keys: KeyRing, expected: dict, s: UserSession, user: User) -> None:
    if not session_mac_valid(keys, s, user.public_id):
        raise AuthIntegrityError(SESSION, s.public_id, "mac_invalid")
    _check_expected(expected, SESSION, s)


def check_token(keys: KeyRing, expected: dict, t: AuthToken, user: User) -> None:
    if not token_mac_valid(keys, t, user.public_id):
        raise AuthIntegrityError(TOKEN, t.public_id, "mac_invalid")
    _check_expected(expected, TOKEN, t)
