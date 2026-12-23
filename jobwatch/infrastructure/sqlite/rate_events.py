"""Durable per-(bucket, key, day) daily rate-limit counters (rate_events
table).

See db.py-style module pattern (mirrors usage.py's bump_usage exactly) +
domain.repositories.RateCounterRepo.
"""
from ..db import conn


def increment(bucket: str, key: str, day: str, limit: int) -> bool:
    """Atomically count one event for (bucket, key, day); False if the daily
    limit is already spent."""
    with conn() as c:
        c.execute("""INSERT INTO rate_events (bucket, key, day, count)
                     VALUES (?, ?, ?, 0)
                     ON CONFLICT (bucket, key, day) DO NOTHING""",
                  (bucket, key, day))
        cur = c.execute("""UPDATE rate_events SET count = count + 1
                           WHERE bucket=? AND key=? AND day=?
                             AND count < ?""",
                        (bucket, key, day, limit))
        return cur.rowcount == 1


class SqliteRateCounterRepo:
    """Implements domain.repositories.RateCounterRepo against the
    rate_events table."""

    def increment(self, bucket: str, key: str, day: str, limit: int) -> bool:
        return increment(bucket, key, day, limit)
