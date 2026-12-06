"""Concurrency-safe daily budget reservation for external inference.

The counters in ``ai_budget`` are unsigned operational data (documented in DATABASE.md) and
are written with ``maintenance_write`` (writer lock + one transaction). Reservation is a single
conditional UPDATE that must affect exactly one row, so concurrent requests can never jointly
exceed the cap. Costs are *estimates* from a conservative configured price: this is an
application safeguard, not a billing guarantee.
"""
from __future__ import annotations

import math

from flask import current_app
from sqlalchemy import update
from sqlalchemy.dialects.sqlite import insert

from ...models import AIBudget, db
from .. import clock
from ..transactions import maintenance_write


def _today() -> str:
    return clock.now_iso()[:10]


def cap_micro_usd() -> int:
    return int(round(float(current_app.config['AI_DAILY_BUDGET_USD']) * 1_000_000))


def estimate_micro_usd(input_chars: int, max_output_tokens: int) -> int:
    """Conservative: ~3 characters per token for input, the full output allowance."""
    tokens = math.ceil(input_chars / 3) + max_output_tokens
    return math.ceil(tokens * float(current_app.config['AI_PRICE_PER_1M_TOKENS_USD']))


def actual_micro_usd(input_tokens, output_tokens, estimate: int) -> int:
    if input_tokens is None or output_tokens is None:
        return estimate  # unknown usage is charged at the full reservation
    return min(estimate, math.ceil((int(input_tokens) + int(output_tokens))
                                   * float(current_app.config['AI_PRICE_PER_1M_TOKENS_USD']))) or 0


def reserve(estimate: int) -> bool:
    day = _today()
    cap = cap_micro_usd()
    max_requests = int(current_app.config['AI_DAILY_REQUEST_CAP'])
    with maintenance_write():
        db.session.execute(insert(AIBudget).values(day=day, requests=0, reserved_micro_usd=0,
                                                   spent_micro_usd=0).on_conflict_do_nothing())
        result = db.session.execute(
            update(AIBudget)
            .where(AIBudget.day == day, AIBudget.requests < max_requests,
                   AIBudget.spent_micro_usd + AIBudget.reserved_micro_usd + estimate <= cap)
            .values(requests=AIBudget.requests + 1, reserved_micro_usd=AIBudget.reserved_micro_usd + estimate))
        if result.rowcount != 1:
            db.session.rollback()
            return False
    return True


def settle(estimate: int, actual: int) -> None:
    """Replace the reservation with the (estimated) actual cost."""
    day = _today()
    with maintenance_write():
        db.session.execute(
            update(AIBudget).where(AIBudget.day == day)
            .values(reserved_micro_usd=AIBudget.reserved_micro_usd - estimate,
                    spent_micro_usd=AIBudget.spent_micro_usd + actual))


def status() -> dict:
    row = db.session.get(AIBudget, _today())
    spent = row.spent_micro_usd if row else 0
    reserved = row.reserved_micro_usd if row else 0
    return {'requests': row.requests if row else 0, 'spent_usd': spent / 1e6, 'reserved_usd': reserved / 1e6,
            'cap_usd': cap_micro_usd() / 1e6, 'request_cap': int(current_app.config['AI_DAILY_REQUEST_CAP'])}
