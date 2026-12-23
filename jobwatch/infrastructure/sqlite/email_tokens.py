"""Single-use confirm/reset tokens (email_tokens table).

See db.py facade + domain.repositories.EmailTokenRepo.
"""
from ..db import conn


def create_email_token(token_hash: str, user_id: str, purpose: str, expires_at: str):
    with conn() as c:
        c.execute("INSERT INTO email_tokens (token_hash, user_id, purpose, expires_at) "
                  "VALUES (?, ?, ?, ?)", (token_hash, user_id, purpose, expires_at))


def consume_email_token(token_hash: str, purpose: str) -> str | None:
    """Single-use: returns user_id and marks used, or None if invalid/expired/used."""
    with conn() as c:
        row = c.execute(
            """SELECT user_id FROM email_tokens
               WHERE token_hash=? AND purpose=? AND used_at IS NULL
                 AND expires_at > datetime('now')""",
            (token_hash, purpose)).fetchone()
        if not row:
            return None
        c.execute("UPDATE email_tokens SET used_at=datetime('now') WHERE token_hash=?",
                  (token_hash,))
        return row["user_id"]


def delete_for_user(user_id: str):
    with conn() as c:
        c.execute("DELETE FROM email_tokens WHERE user_id=?", (user_id,))


class SqliteEmailTokenRepo:
    """Implements domain.repositories.EmailTokenRepo against email_tokens."""

    def create_email_token(self, token_hash: str, user_id: str, purpose: str,
                           expires_at: str) -> None:
        create_email_token(token_hash, user_id, purpose, expires_at)

    def consume_email_token(self, token_hash: str, purpose: str) -> str | None:
        return consume_email_token(token_hash, purpose)

    def delete_for_user(self, user_id: str) -> None:
        delete_for_user(user_id)
