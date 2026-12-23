"""Generated resume/cover-letter artifacts (tailor_history table).

See db.py facade + domain.repositories.TailorHistoryRepo.
"""
from ...domain.entities import TailorHistoryEntry
from ..db import conn


def add_tailor_result(user_id: str, job_id: str, filename: str,
                      docx_filename: str | None = None, kind: str = "resume"):
    with conn() as c:
        c.execute("INSERT INTO tailor_history (user_id, job_id, filename, "
                  "docx_filename, kind) VALUES (?, ?, ?, ?, ?)",
                  (user_id, job_id, filename, docx_filename, kind))


def pdf_owner(filename: str) -> str | None:
    with conn() as c:
        row = c.execute("SELECT user_id FROM tailor_history WHERE filename=?",
                        (filename,)).fetchone()
        return row["user_id"] if row else None


def pdf_meta(filename: str) -> dict | None:
    """user_id, kind, docx_filename, job_id for a tailored pdf — one lookup
    for the editor routes (owner check + css choice + docx re-render)."""
    with conn() as c:
        row = c.execute(
            "SELECT user_id, kind, docx_filename, job_id FROM tailor_history "
            "WHERE filename=?", (filename,)).fetchone()
        return dict(row) if row else None


def docx_owner(filename: str) -> str | None:
    with conn() as c:
        row = c.execute("SELECT user_id FROM tailor_history WHERE docx_filename=?",
                        (filename,)).fetchone()
        return row["user_id"] if row else None


def get_tailor_history(user_id: str, job_ids: list[str]) -> dict[str, list[dict]]:
    """Return {job_id: [{filename, created_at}, ...]} newest-first."""
    if not job_ids:
        return {}
    placeholders = ",".join("?" * len(job_ids))
    with conn() as c:
        rows = c.execute(
            f"SELECT job_id, filename, docx_filename, kind, created_at "
            f"FROM tailor_history "
            f"WHERE user_id=? AND job_id IN ({placeholders}) "
            f"ORDER BY created_at DESC",
            [user_id, *job_ids]).fetchall()
    result: dict[str, list[dict]] = {}
    for r in rows:
        result.setdefault(r["job_id"], []).append(dict(r))
    return result


def list_for_user(user_id: str) -> list[dict]:
    """Every tailor_history row for this user, newest-first, regardless of
    job_id — see domain.repositories.TailorHistoryRepo.list_for_user."""
    with conn() as c:
        rows = c.execute(
            "SELECT job_id, filename, docx_filename, kind, id, created_at "
            "FROM tailor_history WHERE user_id=? ORDER BY created_at DESC",
            (user_id,)).fetchall()
    return [dict(r) for r in rows]


def counts_for_user(user_id: str, month_prefix: str) -> dict:
    """Lifetime and current-month counts of generated resumes and cover
    letters for one user, split by the `kind` column ('resume' | 'cover').
    Each tailor_history row is one generated document, so a re-tailor counts
    again — this is document volume, the cost driver, not distinct jobs.
    `month_prefix` is 'YYYY-MM%' matched against created_at (the generation
    time, 'YYYY-MM-DD HH:MM:SS'). SUM(CASE...) keeps the query backend-neutral
    (see infrastructure/sqlite/jobs.py stats_for_user)."""
    with conn() as c:
        row = c.execute(
            """SELECT
                 SUM(CASE WHEN kind='resume' THEN 1 ELSE 0 END) AS resume_total,
                 SUM(CASE WHEN kind='resume' AND created_at LIKE ?
                          THEN 1 ELSE 0 END) AS resume_month,
                 SUM(CASE WHEN kind='cover' THEN 1 ELSE 0 END) AS cover_total,
                 SUM(CASE WHEN kind='cover' AND created_at LIKE ?
                          THEN 1 ELSE 0 END) AS cover_month
               FROM tailor_history WHERE user_id=?""",
            (month_prefix, month_prefix, user_id)).fetchone()
    return {k: int(row[k] or 0) for k in
            ("resume_total", "resume_month", "cover_total", "cover_month")}


def delete_for_user(user_id: str):
    with conn() as c:
        c.execute("DELETE FROM tailor_history WHERE user_id=?", (user_id,))


class SqliteTailorHistoryRepo:
    """Implements domain.repositories.TailorHistoryRepo against tailor_history."""

    def add_tailor_result(self, user_id: str, job_id: str, filename: str,
                          docx_filename: str | None = None,
                          kind: str = "resume") -> None:
        add_tailor_result(user_id, job_id, filename, docx_filename, kind)

    def counts_for_user(self, user_id: str, month_prefix: str) -> dict:
        return counts_for_user(user_id, month_prefix)

    def pdf_owner(self, filename: str) -> str | None:
        return pdf_owner(filename)

    def pdf_meta(self, filename: str) -> dict | None:
        return pdf_meta(filename)

    def docx_owner(self, filename: str) -> str | None:
        return docx_owner(filename)

    def get_tailor_history(self, user_id: str,
                           job_ids: list[str]) -> dict[str, list[TailorHistoryEntry]]:
        raw = get_tailor_history(user_id, job_ids)
        return {
            jid: [TailorHistoryEntry(user_id=user_id, **entry)
                  for entry in entries]
            for jid, entries in raw.items()
        }

    def list_for_user(self, user_id: str) -> list[TailorHistoryEntry]:
        return [TailorHistoryEntry(user_id=user_id, **entry)
                for entry in list_for_user(user_id)]

    def delete_for_user(self, user_id: str) -> None:
        delete_for_user(user_id)
