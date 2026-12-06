"""Account workflows: registration, email confirmation, login, sessions, password reset
and change, profile. All mutations run inside ``audited_write`` and follow one rule:

    A signed row is verified (MAC + expected audited state) BEFORE it is modified and
    re-signed. Re-signing an unverified row would launder tampering.

Expensive Argon2 work happens outside the writer lock; inside the lock the row's
state_version is re-checked so a concurrent change cannot be overwritten.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import timedelta

from flask import current_app
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from ..models import AuthToken, User, UserSession, db
from ..security import passwords, tokens
from ..security.keys import KeyRing
from . import clock
from .auth_state import (
    SESSION,
    TOKEN,
    USER,
    AuthIntegrityError,
    check_session,
    check_token,
    check_user,
    sign_session,
    sign_token,
    sign_user,
    token_payload,
)
from .integrity import DOMAIN_LOG_PSEUDONYM, DOMAIN_TOKEN, derive, mac
from .transactions import Tx, audited_write
from .verification import get_runtime

CONFIRM, RESET = "confirm_email", "reset_password"


class InvalidToken(Exception):
    """Token unknown, expired, consumed, superseded or bound to old credentials."""


class UsernameTaken(Exception):
    pass


class StaleState(Exception):
    """The account changed while the request was being processed; ask the user to retry."""


def _keys() -> KeyRing:
    return get_runtime().keys


def _expected() -> dict:
    return get_runtime().expected


def pseudonym(value: str) -> str:
    """Stable, non-reversible identifier for audit details (never store raw usernames of
    unknown accounts: users sometimes type passwords into the username field)."""
    key = derive(_keys().audit, DOMAIN_LOG_PSEUDONYM)
    return mac(key, DOMAIN_LOG_PSEUDONYM, value.casefold())[:16]


def normalize_username(value: str) -> str:
    return (value or "").strip().lower()


def normalize_email(value: str) -> str:
    return (value or "").strip().lower()


def find_user_by_username(username: str) -> User | None:
    return db.session.execute(select(User).where(User.username == normalize_username(username))).scalar_one_or_none()


def find_user_by_email(email: str) -> User | None:
    return db.session.execute(select(User).where(User.email == normalize_email(email))).scalar_one_or_none()


def _now() -> str:
    return clock.now_iso()


def _cfg(name: str):
    return current_app.config[name]


# --------------------------------------------------------------------------- tokens
def _issue_token(tx: Tx, user: User, purpose: str, ttl: timedelta, actor: str | None) -> str:
    keys, expected = _keys(), _expected()
    active = db.session.execute(
        select(AuthToken).where(
            AuthToken.user_id == user.id,
            AuthToken.purpose == purpose,
            AuthToken.consumed_at.is_(None),
            AuthToken.superseded_at.is_(None),
        )
    ).scalars().all()
    now = _now()
    for old in active:
        check_token(keys, expected, old, user)  # never re-sign an unverified row
        old.superseded_at = now
        old.state_version += 1
        sign_token(keys, old, user.public_id)
        tx.state_event("AUTH_TOKEN_SUPERSEDED", TOKEN, old, actor=actor, details={"purpose": purpose})
    raw = tokens.new_token()
    token = AuthToken(
        public_id=str(uuid.uuid4()),
        user_id=user.id,
        purpose=purpose,
        token_digest=tokens.digest(raw),
        credential_version=user.credential_version,
        created_at=now,
        expires_at=clock.after(ttl),
        state_version=1,
        row_mac="",
    )
    sign_token(keys, token, user.public_id)
    db.session.add(token)
    db.session.flush()
    tx.state_event("AUTH_TOKEN_ISSUED", TOKEN, token, actor=actor, details={"purpose": purpose})
    return raw


def _tokens_issued_since(user: User, purpose: str, delta: timedelta) -> int:
    since = clock.iso(clock.utcnow() - delta)
    return db.session.execute(
        select(func.count(AuthToken.id)).where(
            AuthToken.user_id == user.id, AuthToken.purpose == purpose, AuthToken.created_at >= since
        )
    ).scalar_one()


def _consume_token(tx: Tx, raw: str, purpose: str) -> tuple[AuthToken, User]:
    """Atomic single-use consumption (inside the writer lock, plus a conditional UPDATE)."""
    if not tokens.well_formed(raw):
        raise InvalidToken()
    keys, expected = _keys(), _expected()
    token = db.session.execute(
        select(AuthToken).where(AuthToken.token_digest == tokens.digest(raw), AuthToken.purpose == purpose)
    ).scalar_one_or_none()
    if token is None:
        raise InvalidToken()
    user = db.session.get(User, token.user_id)
    check_token(keys, expected, token, user)
    check_user(keys, expected, user)
    now = _now()
    if (
        token.consumed_at
        or token.superseded_at
        or now >= token.expires_at
        or token.credential_version != user.credential_version
    ):
        raise InvalidToken()
    new_payload = token_payload(token, user.public_id)
    new_payload.update(consumed_at=now, state_version=token.state_version + 1)
    new_mac = mac(keys.session, DOMAIN_TOKEN, new_payload)
    result = db.session.execute(
        update(AuthToken)
        .where(
            AuthToken.id == token.id,
            AuthToken.consumed_at.is_(None),
            AuthToken.superseded_at.is_(None),
            AuthToken.state_version == token.state_version,
            AuthToken.row_mac == token.row_mac,
        )
        .values(consumed_at=now, state_version=token.state_version + 1, row_mac=new_mac)
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        raise InvalidToken()
    db.session.refresh(token)
    tx.state_event("AUTH_TOKEN_CONSUMED", TOKEN, token, actor=user.public_id, details={"purpose": purpose})
    return token, user


# --------------------------------------------------------------------------- registration
@dataclass
class RegistrationResult:
    status: str  # "created" | "email_in_use"
    email: str
    raw_token: str | None = None
    user_full_name: str = ""


def register(*, full_name: str, username: str, email: str, specialty: str, password: str) -> RegistrationResult:
    username, email = normalize_username(username), normalize_email(email)
    password_hash = passwords.hash_password(password)  # same cost on every path
    try:
        with audited_write() as tx:
            if find_user_by_username(username) is not None:
                tx.audit(action="REGISTRATION_USERNAME_IN_USE", outcome="info", details={"username": pseudonym(username)})
                return RegistrationResult("username_in_use", email)
            if find_user_by_email(email) is not None:
                tx.audit(action="REGISTRATION_EMAIL_IN_USE", outcome="info", details={"email": pseudonym(email)})
                return RegistrationResult("email_in_use", email)
            user = User(
                public_id=str(uuid.uuid4()),
                username=username,
                email=email,
                full_name=full_name.strip(),
                specialty=specialty,
                password_hash=password_hash,
                email_confirmed_at=None,
                credential_version=1,
                state_version=1,
                created_at=_now(),
                row_mac="",
            )
            sign_user(_keys(), user)
            db.session.add(user)
            db.session.flush()
            tx.state_event("USER_REGISTERED", USER, user, actor=user.public_id)
            raw = _issue_token(tx, user, CONFIRM, timedelta(hours=_cfg("AURA_CONFIRM_TOKEN_HOURS")), user.public_id)
            return RegistrationResult("created", email, raw, user.full_name)
    except IntegrityError:
        raise UsernameTaken() from None


def confirm_email(raw: str) -> User:
    with audited_write() as tx:
        _token, user = _consume_token(tx, raw, CONFIRM)
        if not user.email_confirmed_at:
            user.email_confirmed_at = _now()
            user.state_version += 1
            sign_user(_keys(), user)
            tx.state_event("EMAIL_CONFIRMED", USER, user, actor=user.public_id)
        return user


@dataclass
class ResendResult:
    email: str
    raw_token: str | None = None
    full_name: str = ""


def resend_confirmation(email: str) -> ResendResult:
    email = normalize_email(email)
    with audited_write() as tx:
        user = find_user_by_email(email)
        if user is None or user.email_confirmed_at:
            tx.audit(action="CONFIRMATION_RESEND_REQUESTED", outcome="info", details={"email": pseudonym(email)})
            return ResendResult(email)
        check_user(_keys(), _expected(), user)
        if _tokens_issued_since(user, CONFIRM, timedelta(hours=1)) >= _cfg("AURA_TOKENS_PER_HOUR"):
            tx.audit(action="CONFIRMATION_RESEND_LIMITED", outcome="denied", target_type=USER, target_public_id=user.public_id)
            return ResendResult(email)
        raw = _issue_token(tx, user, CONFIRM, timedelta(hours=_cfg("AURA_CONFIRM_TOKEN_HOURS")), None)
        return ResendResult(email, raw, user.full_name)


# --------------------------------------------------------------------------- sessions
def _create_session(tx: Tx, user: User, user_agent: str) -> str:
    keys = _keys()
    now = clock.utcnow()
    raw = tokens.new_token()
    session = UserSession(
        public_id=str(uuid.uuid4()),
        user_id=user.id,
        token_digest=tokens.digest(raw),
        credential_version=user.credential_version,
        created_at=clock.iso(now),
        absolute_expires_at=clock.iso(now + timedelta(hours=_cfg("AURA_SESSION_ABSOLUTE_HOURS"))),
        revoked_at=None,
        revoke_reason=None,
        state_version=1,
        row_mac="",
        last_seen_at=clock.iso(now),
        idle_expires_at=clock.iso(now + timedelta(minutes=_cfg("AURA_SESSION_IDLE_MINUTES"))),
        user_agent=(user_agent or "")[:160],
    )
    sign_session(keys, session, user.public_id)
    db.session.add(session)
    db.session.flush()
    tx.state_event("SESSION_CREATED", SESSION, session, actor=user.public_id)
    return raw


def _revoke(tx: Tx, session: UserSession, user: User, reason: str, actor: str | None) -> bool:
    if session.revoked_at:
        return False
    try:
        check_session(_keys(), _expected(), session, user)
    except AuthIntegrityError:
        return False  # untrusted row: never re-sign it; it is already rejected on use
    session.revoked_at = _now()
    session.revoke_reason = reason
    session.state_version += 1
    sign_session(_keys(), session, user.public_id)
    tx.state_event("SESSION_REVOKED", SESSION, session, actor=actor, details={"reason": reason})
    return True


def _revoke_all(tx: Tx, user: User, reason: str, actor: str | None, keep_public_id: str | None = None) -> int:
    now = _now()
    sessions = db.session.execute(
        select(UserSession).where(
            UserSession.user_id == user.id,
            UserSession.revoked_at.is_(None),
            UserSession.absolute_expires_at > now,
        )
    ).scalars().all()
    return sum(_revoke(tx, s, user, reason, actor) for s in sessions if s.public_id != keep_public_id)


def active_sessions(user: User) -> list[UserSession]:
    now = _now()
    return db.session.execute(
        select(UserSession)
        .where(
            UserSession.user_id == user.id,
            UserSession.revoked_at.is_(None),
            UserSession.absolute_expires_at > now,
            UserSession.idle_expires_at > now,
            UserSession.credential_version == user.credential_version,
        )
        .order_by(UserSession.created_at.desc())
    ).scalars().all()


def revoke_session(user_public_id: str, session_public_id: str, reason: str) -> bool:
    """Revoke one of the user's own sessions (ownership enforced in the query)."""
    with audited_write() as tx:
        user = db.session.execute(select(User).where(User.public_id == user_public_id)).scalar_one()
        session = db.session.execute(
            select(UserSession).where(UserSession.public_id == session_public_id, UserSession.user_id == user.id)
        ).scalar_one_or_none()
        if session is None:
            tx.audit(action="SESSION_REVOKE_DENIED", outcome="denied", actor_public_id=user_public_id,
                     target_type=SESSION, target_public_id=session_public_id[:36])
            return False
        done = _revoke(tx, session, user, reason, user_public_id)
        if not done:
            tx.audit(action="SESSION_REVOKE_NOOP", outcome="info", actor_public_id=user_public_id,
                     target_type=SESSION, target_public_id=session.public_id)
        return done


def revoke_other_sessions(user_public_id: str, current_session_public_id: str) -> int:
    with audited_write() as tx:
        user = db.session.execute(select(User).where(User.public_id == user_public_id)).scalar_one()
        count = _revoke_all(tx, user, "signed_out_elsewhere", user_public_id, keep_public_id=current_session_public_id)
        tx.audit(action="OTHER_SESSIONS_REVOKED", outcome="success", actor_public_id=user_public_id,
                 target_type=USER, target_public_id=user_public_id, details={"count": count})
        return count


# --------------------------------------------------------------------------- login / logout
@dataclass
class LoginResult:
    status: str  # "ok" | "invalid" | "unconfirmed" | "integrity"
    raw_session: str | None = None
    user: User | None = None


def login(username: str, password: str, *, user_agent: str, previous_session_token: str | None) -> LoginResult:
    username = normalize_username(username)
    user = find_user_by_username(username)
    if user is None:
        passwords.burn_equivalent_work(password)
        with audited_write() as tx:
            tx.audit(action="LOGIN_FAILURE", outcome="failure", details={"reason": "invalid", "username": pseudonym(username)})
        return LoginResult("invalid")
    snapshot_version = user.state_version
    if not passwords.verify_password(user.password_hash, password):
        with audited_write() as tx:
            tx.audit(action="LOGIN_FAILURE", outcome="failure", target_type=USER,
                     target_public_id=user.public_id, details={"reason": "invalid"})
        return LoginResult("invalid")
    # Correct password: from here on, revealing account state is not an enumeration risk.
    check_user(_keys(), _expected(), user)  # raises AuthIntegrityError (fail closed)
    if not user.email_confirmed_at:
        with audited_write() as tx:
            tx.audit(action="LOGIN_REJECTED_UNCONFIRMED", outcome="denied", target_type=USER, target_public_id=user.public_id)
        return LoginResult("unconfirmed", user=user)
    rehash = passwords.hash_password(password) if passwords.needs_rehash(user.password_hash) else None
    user_public_id = user.public_id
    with audited_write() as tx:
        user = db.session.execute(select(User).where(User.public_id == user_public_id)).scalar_one()
        check_user(_keys(), _expected(), user)
        if user.state_version != snapshot_version:
            raise StaleState()
        if rehash:
            user.password_hash = rehash
            user.state_version += 1
            sign_user(_keys(), user)
            tx.state_event("PASSWORD_REHASHED", USER, user, actor=user.public_id)
        if previous_session_token and tokens.well_formed(previous_session_token):
            old = db.session.execute(
                select(UserSession).where(UserSession.token_digest == tokens.digest(previous_session_token))
            ).scalar_one_or_none()
            if old is not None:
                owner = db.session.get(User, old.user_id)
                _revoke(tx, old, owner, "rotated_on_login", user.public_id)
        raw = _create_session(tx, user, user_agent)
        tx.audit(action="LOGIN_SUCCESS", outcome="success", actor_public_id=user.public_id,
                 target_type=USER, target_public_id=user.public_id)
        return LoginResult("ok", raw, user)


def logout(user_public_id: str, session_public_id: str) -> None:
    with audited_write() as tx:
        user = db.session.execute(select(User).where(User.public_id == user_public_id)).scalar_one()
        session = db.session.execute(
            select(UserSession).where(UserSession.public_id == session_public_id, UserSession.user_id == user.id)
        ).scalar_one_or_none()
        if session is not None:
            _revoke(tx, session, user, "logout", user_public_id)
        tx.audit(action="LOGOUT", outcome="success", actor_public_id=user_public_id,
                 target_type=USER, target_public_id=user_public_id)


# --------------------------------------------------------------------------- password reset / change
@dataclass
class ResetRequestResult:
    email: str
    raw_token: str | None = None
    full_name: str = ""


def request_password_reset(email: str) -> ResetRequestResult:
    email = normalize_email(email)
    with audited_write() as tx:
        user = find_user_by_email(email)
        if user is None or not user.email_confirmed_at:
            tx.audit(action="PASSWORD_RESET_REQUESTED", outcome="info", details={"email": pseudonym(email)})
            return ResetRequestResult(email)
        check_user(_keys(), _expected(), user)
        if _tokens_issued_since(user, RESET, timedelta(hours=1)) >= _cfg("AURA_TOKENS_PER_HOUR"):
            tx.audit(action="PASSWORD_RESET_LIMITED", outcome="denied", target_type=USER, target_public_id=user.public_id)
            return ResetRequestResult(email)
        raw = _issue_token(tx, user, RESET, timedelta(minutes=_cfg("AURA_RESET_TOKEN_MINUTES")), None)
        tx.audit(action="PASSWORD_RESET_REQUESTED", outcome="info", target_type=USER, target_public_id=user.public_id)
        return ResetRequestResult(email, raw, user.full_name)


def reset_token_owner(raw: str) -> User | None:
    """Read-only lookup used to apply the personal-information password rules."""
    if not tokens.well_formed(raw):
        return None
    token = db.session.execute(
        select(AuthToken).where(AuthToken.token_digest == tokens.digest(raw), AuthToken.purpose == RESET)
    ).scalar_one_or_none()
    return db.session.get(User, token.user_id) if token else None


def reset_password(raw: str, new_password: str) -> User:
    new_hash = passwords.hash_password(new_password)
    with audited_write() as tx:
        _token, user = _consume_token(tx, raw, RESET)
        user.password_hash = new_hash
        user.credential_version += 1
        user.state_version += 1
        sign_user(_keys(), user)
        tx.state_event("PASSWORD_RESET", USER, user, actor=user.public_id)
        _revoke_all(tx, user, "password_reset", user.public_id)
        return user


class WrongPassword(Exception):
    pass


def change_password(user_public_id: str, current_password: str, new_password: str, *, user_agent: str) -> str:
    """Verify the current password, rotate credentials, revoke every session and return a
    fresh session token for the caller."""
    user = db.session.execute(select(User).where(User.public_id == user_public_id)).scalar_one()
    snapshot_version = user.state_version
    if not passwords.verify_password(user.password_hash, current_password):
        with audited_write() as tx:
            tx.audit(action="PASSWORD_CHANGE_FAILED", outcome="failure", actor_public_id=user_public_id,
                     target_type=USER, target_public_id=user_public_id, details={"reason": "wrong_current_password"})
        raise WrongPassword()
    new_hash = passwords.hash_password(new_password)
    with audited_write() as tx:
        user = db.session.execute(select(User).where(User.public_id == user_public_id)).scalar_one()
        check_user(_keys(), _expected(), user)
        if user.state_version != snapshot_version:
            raise StaleState()
        user.password_hash = new_hash
        user.credential_version += 1
        user.state_version += 1
        sign_user(_keys(), user)
        tx.state_event("PASSWORD_CHANGED", USER, user, actor=user_public_id)
        _revoke_all(tx, user, "password_changed", user_public_id)
        return _create_session(tx, user, user_agent)


def update_profile(user_public_id: str, *, full_name: str, specialty: str) -> None:
    with audited_write() as tx:
        user = db.session.execute(select(User).where(User.public_id == user_public_id)).scalar_one()
        check_user(_keys(), _expected(), user)
        user.full_name = full_name.strip()
        user.specialty = specialty
        user.state_version += 1
        sign_user(_keys(), user)
        tx.state_event("PROFILE_UPDATED", USER, user, actor=user_public_id)
