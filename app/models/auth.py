"""Authentication state. Every security-relevant column is covered by ``row_mac``
(HMAC under the session key, see app/services/auth_state.py). Columns marked UNSIGNED
are operational metadata that cannot grant access."""

from __future__ import annotations

from sqlalchemy import CheckConstraint, Index

from . import db

TOKEN_PURPOSES = ("confirm_email", "reset_password")


class User(db.Model):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("length(username) BETWEEN 3 AND 32", name="ck_user_username_len"),
        CheckConstraint("credential_version >= 1", name="ck_user_cv"),
        CheckConstraint("state_version >= 1", name="ck_user_sv"),
    )

    id = db.Column(db.Integer, primary_key=True)
    public_id = db.Column(db.String(36), nullable=False, unique=True)
    username = db.Column(db.String(32), nullable=False, unique=True)
    email = db.Column(db.String(254), nullable=False, unique=True)
    full_name = db.Column(db.String(120), nullable=False)
    specialty = db.Column(db.String(40), nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    email_confirmed_at = db.Column(db.String(27))
    credential_version = db.Column(db.Integer, nullable=False, default=1)
    state_version = db.Column(db.Integer, nullable=False, default=1)
    created_at = db.Column(db.String(27), nullable=False)
    row_mac = db.Column(db.String(64), nullable=False)

    sessions = db.relationship("UserSession", back_populates="user", lazy="dynamic")


class UserSession(db.Model):
    __tablename__ = "user_sessions"
    __table_args__ = (
        CheckConstraint("state_version >= 1", name="ck_session_sv"),
        Index("ix_session_user", "user_id"),
    )

    id = db.Column(db.Integer, primary_key=True)
    public_id = db.Column(db.String(36), nullable=False, unique=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    token_digest = db.Column(db.String(64), nullable=False, unique=True)
    credential_version = db.Column(db.Integer, nullable=False)
    created_at = db.Column(db.String(27), nullable=False)
    absolute_expires_at = db.Column(db.String(27), nullable=False)
    revoked_at = db.Column(db.String(27))
    revoke_reason = db.Column(db.String(32))
    state_version = db.Column(db.Integer, nullable=False, default=1)
    row_mac = db.Column(db.String(64), nullable=False)
    # Activity and idle expiry are signed; user_agent is unsigned metadata.
    last_seen_at = db.Column(db.String(27), nullable=False)
    idle_expires_at = db.Column(db.String(27), nullable=False)
    user_agent = db.Column(db.String(160), nullable=False, default="")

    user = db.relationship("User", back_populates="sessions")


class AuthToken(db.Model):
    __tablename__ = "auth_tokens"
    __table_args__ = (
        CheckConstraint("purpose IN ('confirm_email','reset_password')", name="ck_token_purpose"),
        CheckConstraint("state_version >= 1", name="ck_token_sv"),
        Index("ix_token_user_purpose", "user_id", "purpose"),
    )

    id = db.Column(db.Integer, primary_key=True)
    public_id = db.Column(db.String(36), nullable=False, unique=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    purpose = db.Column(db.String(16), nullable=False)
    token_digest = db.Column(db.String(64), nullable=False, unique=True)
    credential_version = db.Column(db.Integer, nullable=False)
    created_at = db.Column(db.String(27), nullable=False)
    expires_at = db.Column(db.String(27), nullable=False)
    consumed_at = db.Column(db.String(27))
    superseded_at = db.Column(db.String(27))
    state_version = db.Column(db.Integer, nullable=False, default=1)
    row_mac = db.Column(db.String(64), nullable=False)

    user = db.relationship("User")
