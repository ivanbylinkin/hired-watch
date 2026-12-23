"""Per-user daily quota counters (usage table).

See db.py facade + domain.repositories.UsageRepo.
"""
from ...domain.entities import UsageRecord
from ..db import conn


def bump_usage(user_id: str, kind: str, limit: int) -> bool:
    """Atomically count one use of `kind` today; False if the daily limit
    is already spent. Abuse containment — a prompt-injected or scripted user
    can burn at most `limit` calls/day."""
    with conn() as c:
        c.execute("""INSERT INTO usage (user_id, day, kind, count)
                     VALUES (?, date('now'), ?, 0)
                     ON CONFLICT (user_id, day, kind) DO NOTHING""",
                  (user_id, kind))
        cur = c.execute("""UPDATE usage SET count = count + 1
                           WHERE user_id=? AND day=date('now') AND kind=?
                             AND count < ?""",
                        (user_id, kind, limit))
        return cur.rowcount == 1


def bump_usage_monthly(user_id: str, kind: str, limit: int) -> bool:
    """Atomically count one use of `kind` this calendar month; False if the
    monthly limit is already spent. Same conditional-increment shape as
    bump_usage, but the period key is the month ('YYYY-MM') stored in the
    `day` column — a distinct row from the daily counters, so the two never
    collide. Backs the per-tier evaluation cap."""
    with conn() as c:
        c.execute("""INSERT INTO usage (user_id, day, kind, count)
                     VALUES (?, strftime('%Y-%m','now'), ?, 0)
                     ON CONFLICT (user_id, day, kind) DO NOTHING""",
                  (user_id, kind))
        cur = c.execute("""UPDATE usage SET count = count + 1
                           WHERE user_id=? AND day=strftime('%Y-%m','now')
                             AND kind=? AND count < ?""",
                        (user_id, kind, limit))
        return cur.rowcount == 1


def list_for_user(user_id: str) -> list[dict]:
    with conn() as c:
        return [dict(r) for r in c.execute(
            "SELECT user_id, day, kind, count FROM usage WHERE user_id=?",
            (user_id,)).fetchall()]


def delete_for_user(user_id: str):
    with conn() as c:
        c.execute("DELETE FROM usage WHERE user_id=?", (user_id,))


class SqliteUsageRepo:
    """Implements domain.repositories.UsageRepo against the usage table."""

    def bump_usage(self, user_id: str, kind: str, limit: int) -> bool:
        return bump_usage(user_id, kind, limit)

    def bump_usage_monthly(self, user_id: str, kind: str, limit: int) -> bool:
        return bump_usage_monthly(user_id, kind, limit)

    def list_for_user(self, user_id: str) -> list[UsageRecord]:
        return [UsageRecord(**r) for r in list_for_user(user_id)]

    def delete_for_user(self, user_id: str) -> None:
        delete_for_user(user_id)
