"""Stripe webhook idempotency ledger (stripe_events table).

See domain.repositories.StripeEventRepo. record() uses INSERT OR IGNORE so a
webhook Stripe retries/replays (or a race with another worker) is detected
and skipped rather than double-processed (e.g. double-crediting a plan
change or double-sending a payment-failed email).
"""
from ..db import conn


def record(event_id: str) -> bool:
    """True the first time event_id is seen (caller should process the
    event); False if it was already recorded (caller should skip it)."""
    with conn() as c:
        cur = c.execute(
            "INSERT OR IGNORE INTO stripe_events (id, created_at) "
            "VALUES (?, datetime('now'))", (event_id,))
        return cur.rowcount == 1


class SqliteStripeEventRepo:
    """Implements domain.repositories.StripeEventRepo against stripe_events."""

    def record(self, event_id: str) -> bool:
        return record(event_id)
