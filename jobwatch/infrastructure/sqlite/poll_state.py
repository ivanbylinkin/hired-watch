"""Cycle/per-user poll progress KV store (poll_state table).

Persists poller.CYCLE/STATUS across restarts so a cycle cut off mid-flight
(e.g. by a deploy) can be detected on the next boot and resumed immediately,
continuing from the same per-user counts instead of restarting from zero.

See db.py facade + domain.repositories.PollStateRepo.
"""
import json
from datetime import datetime, timezone

from ..db import conn


def _kv_set(c, key: str, value: dict):
    c.execute("INSERT INTO poll_state (key, value) VALUES (?, ?) "
              "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
              (key, json.dumps(value)))


def get_cycle_state() -> dict:
    with conn() as c:
        row = c.execute("SELECT value FROM poll_state WHERE key='cycle'").fetchone()
        return json.loads(row["value"]) if row else {}


def set_cycle_state(state: dict):
    with conn() as c:
        _kv_set(c, "cycle", state)


def set_user_status(user_id: str, status: dict):
    with conn() as c:
        _kv_set(c, f"status:{user_id}", status)


def load_all_user_status() -> dict[str, dict]:
    with conn() as c:
        rows = c.execute(
            "SELECT key, value FROM poll_state WHERE key LIKE 'status:%'").fetchall()
    return {r["key"][len("status:"):]: json.loads(r["value"]) for r in rows}


def reset_all_user_status():
    with conn() as c:
        c.execute("DELETE FROM poll_state WHERE key LIKE 'status:%'")


def delete_user_keys(user_id: str):
    """Delete this user's poll_state rows (account deletion) — the
    'status:{user_id}' key set_user_status writes plus the daily digest's
    'digest_last:{user_id}' marker (application/send_daily_digests.py)."""
    with conn() as c:
        c.execute("DELETE FROM poll_state WHERE key IN (?, ?)",
                  (f"status:{user_id}", f"digest_last:{user_id}"))


def get_kv(key: str) -> dict | None:
    """Generic read of one poll_state row — used for keys that don't have
    their own named accessor above: search_runner's per-source circuit
    breaker state ("breaker:{source}", infra-to-infra module import) and,
    via PollStateRepo.get_kv/set_kv, the daily digest's per-user marker
    ("digest_last:{user_id}", application/send_daily_digests.py)."""
    with conn() as c:
        row = c.execute("SELECT value FROM poll_state WHERE key=?", (key,)).fetchone()
        return json.loads(row["value"]) if row else None


def set_kv(key: str, value: dict) -> None:
    with conn() as c:
        _kv_set(c, key, value)


def write_health_probe():
    """GET /health's write-probe: a real SELECT + KV write against the live
    db file (not just process liveness). Any sqlite3 exception (locked file,
    disk full, corrupt db, ...) propagates to the caller uncaught — that's
    the signal the route uses to return 503."""
    with conn() as c:
        c.execute("SELECT 1")
        _kv_set(c, "health_probe", {"at": datetime.now(timezone.utc).isoformat()})


class SqlitePollStateRepo:
    """Implements domain.repositories.PollStateRepo against poll_state."""

    def get_cycle_state(self) -> dict:
        return get_cycle_state()

    def set_cycle_state(self, state: dict) -> None:
        set_cycle_state(state)

    def set_user_status(self, user_id: str, status: dict) -> None:
        set_user_status(user_id, status)

    def load_all_user_status(self) -> dict[str, dict]:
        return load_all_user_status()

    def reset_all_user_status(self) -> None:
        reset_all_user_status()

    def delete_user_keys(self, user_id: str) -> None:
        delete_user_keys(user_id)

    def get_kv(self, key: str) -> dict | None:
        return get_kv(key)

    def set_kv(self, key: str, value: dict) -> None:
        set_kv(key, value)

    def write_health_probe(self) -> None:
        write_health_probe()
