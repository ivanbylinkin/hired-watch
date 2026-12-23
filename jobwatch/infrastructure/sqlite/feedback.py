"""Site-wide feedback widget submissions (feedback table). See db.py-style
facade + domain.repositories.FeedbackRepo.
"""
from ...domain.entities import FeedbackEntry
from ..db import conn


def add(message: str, user_id: str | None = None, email: str | None = None,
        page_path: str | None = None):
    with conn() as c:
        c.execute(
            "INSERT INTO feedback (user_id, email, message, page_path, created_at) "
            "VALUES (?, ?, ?, ?, datetime('now'))",
            (user_id, email, message, page_path))


def list_all() -> list[dict]:
    with conn() as c:
        rows = c.execute(
            "SELECT * FROM feedback ORDER BY created_at DESC").fetchall()
        return [dict(r) for r in rows]


def _to_entry(row: dict) -> FeedbackEntry:
    return FeedbackEntry(
        id=row["id"], message=row["message"], user_id=row["user_id"],
        email=row["email"], page_path=row["page_path"],
        created_at=row["created_at"])


class SqliteFeedbackRepo:
    """Implements domain.repositories.FeedbackRepo against the feedback table."""

    def add(self, message: str, user_id: str | None = None,
            email: str | None = None, page_path: str | None = None) -> None:
        add(message, user_id, email, page_path)

    def list_all(self) -> list[FeedbackEntry]:
        return [_to_entry(r) for r in list_all()]
