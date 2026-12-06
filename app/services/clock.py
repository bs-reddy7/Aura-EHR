"""UTC clock and the canonical timestamp format.

Timestamps are stored as fixed-width ISO-8601 UTC strings (``2026-12-03T12:00:00.000000Z``)
so they serialize deterministically and compare correctly as text in SQLite.
Tests may monkeypatch ``utcnow``; always call it through this module.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

_FORMAT = "%Y-%m-%dT%H:%M:%S.%fZ"


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).strftime(_FORMAT)


def now_iso() -> str:
    return iso(utcnow())


def parse(value: str) -> datetime:
    return datetime.strptime(value, _FORMAT).replace(tzinfo=timezone.utc)


def after(delta: timedelta) -> str:
    return iso(utcnow() + delta)
