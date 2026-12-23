"""Public-beta waitlist (waitlist table). See db.py-style facade +
domain.repositories.WaitlistRepo.
"""
from ...domain.entities import WaitlistEntry
from ..db import conn


def add(email: str):
    with conn() as c:
        c.execute("INSERT OR IGNORE INTO waitlist (email, created_at) "
                  "VALUES (?, datetime('now'))", (email.lower(),))


def get(email: str) -> dict | None:
    with conn() as c:
        row = c.execute("SELECT * FROM waitlist WHERE email=?",
                        (email.lower(),)).fetchone()
        return dict(row) if row else None


def list_all() -> list[dict]:
    with conn() as c:
        rows = c.execute(
            "SELECT * FROM waitlist ORDER BY created_at").fetchall()
        return [dict(r) for r in rows]


def mark_invited(email: str, token_hash: str):
    with conn() as c:
        c.execute("UPDATE waitlist SET invited_at=datetime('now'), "
                  "invite_token_hash=? WHERE email=?",
                  (token_hash, email.lower()))


def remove(email: str):
    with conn() as c:
        c.execute("DELETE FROM waitlist WHERE email=?", (email.lower(),))


def _to_entry(row: dict) -> WaitlistEntry:
    return WaitlistEntry(
        email=row["email"], created_at=row["created_at"],
        invited_at=row["invited_at"],
        invite_token_hash=row["invite_token_hash"])


class SqliteWaitlistRepo:
    """Implements domain.repositories.WaitlistRepo against the waitlist table."""

    def add(self, email: str) -> None:
        add(email)

    def get(self, email: str) -> WaitlistEntry | None:
        row = get(email)
        return _to_entry(row) if row else None

    def list_all(self) -> list[WaitlistEntry]:
        return [_to_entry(r) for r in list_all()]

    def mark_invited(self, email: str, token_hash: str) -> None:
        mark_invited(email, token_hash)

    def remove(self, email: str) -> None:
        remove(email)
