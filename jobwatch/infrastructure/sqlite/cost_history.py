"""Per-user monthly LLM-cost snapshots (cost_history table).

OpenRouter's per-user key usage resets every month (credit.py provisions keys
with limit_reset='monthly'), so month-to-date spend is the only figure the API
exposes — the running lifetime total is lost at each reset. This table keeps
it: the admin panel snapshots each user's current-month spend on every load
(snapshot() is an upsert keyed on user_id+month), so the row for a past month
retains the last value seen before the reset, and the lifetime total is just
the sum of every month's row.

See db.py facade + domain.repositories.CostHistoryRepo.
"""
from ..db import conn


def snapshot(user_id: str, month: str, cost: float) -> None:
    """Record (or overwrite) this user's spend for `month` ('YYYY-MM'). Called
    with the live month-to-date figure, so the current month's row tracks the
    latest reading and past months keep their final pre-reset value."""
    with conn() as c:
        c.execute(
            "INSERT INTO cost_history (user_id, month, cost) VALUES (?, ?, ?) "
            "ON CONFLICT (user_id, month) DO UPDATE SET "
            "cost=excluded.cost, recorded_at=datetime('now')",
            (user_id, month, cost))


def total_for_user(user_id: str) -> float:
    """Lifetime cost = sum of every monthly snapshot for this user."""
    with conn() as c:
        row = c.execute(
            "SELECT COALESCE(SUM(cost), 0) AS total FROM cost_history "
            "WHERE user_id=?", (user_id,)).fetchone()
        return float(row["total"]) if row else 0.0


def delete_for_user(user_id: str) -> None:
    with conn() as c:
        c.execute("DELETE FROM cost_history WHERE user_id=?", (user_id,))


class SqliteCostHistoryRepo:
    """Implements domain.repositories.CostHistoryRepo against cost_history."""

    def snapshot(self, user_id: str, month: str, cost: float) -> None:
        snapshot(user_id, month, cost)

    def total_for_user(self, user_id: str) -> float:
        return total_for_user(user_id)

    def delete_for_user(self, user_id: str) -> None:
        delete_for_user(user_id)
