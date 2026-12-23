"""Cookie sessions (sessions table). See db.py facade + domain.repositories.SessionRepo.

prune_expired lives here (not on email_tokens.py) even though it also sweeps
expired email_tokens rows — it's the caller-facing "sweep stale auth state"
operation, per the domain.repositories module note.
"""
from ...domain.entities import User
from ..db import conn
from .users import _to_user


def create_session(token_hash: str, user_id: str, expires_at: str):
    with conn() as c:
        c.execute("INSERT INTO sessions (token_hash, user_id, expires_at) "
                  "VALUES (?, ?, ?)", (token_hash, user_id, expires_at))


def get_session_user(token_hash: str) -> dict | None:
    """Return the user for a live session, or None."""
    with conn() as c:
        row = c.execute(
            """SELECT u.* FROM sessions s JOIN users u ON u.id = s.user_id
               WHERE s.token_hash=? AND s.expires_at > datetime('now')
                 AND u.is_active=1""",
            (token_hash,)).fetchone()
        return dict(row) if row else None


def delete_session(token_hash: str):
    with conn() as c:
        c.execute("DELETE FROM sessions WHERE token_hash=?", (token_hash,))


def delete_user_sessions(user_id: str):
    with conn() as c:
        c.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))


def prune_expired():
    with conn() as c:
        c.execute("DELETE FROM sessions WHERE expires_at <= datetime('now')")
        c.execute("DELETE FROM email_tokens WHERE expires_at <= datetime('now')")


class SqliteSessionRepo:
    """Implements domain.repositories.SessionRepo against the sessions table."""

    def create_session(self, token_hash: str, user_id: str, expires_at: str) -> None:
        create_session(token_hash, user_id, expires_at)

    def get_session_user(self, token_hash: str) -> User | None:
        row = get_session_user(token_hash)
        return _to_user(row) if row else None

    def delete_session(self, token_hash: str) -> None:
        delete_session(token_hash)

    def delete_user_sessions(self, user_id: str) -> None:
        delete_user_sessions(user_id)

    def prune_expired(self) -> None:
        prune_expired()
