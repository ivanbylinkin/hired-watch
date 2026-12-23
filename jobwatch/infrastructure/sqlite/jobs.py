"""Scraped jobs, per user (jobs table). See db.py facade + domain.repositories.JobRepo."""
from ...domain.entities import Job
from ..db import conn


def is_seen(user_id: str, job_id: str) -> bool:
    with conn() as c:
        return c.execute("SELECT 1 FROM jobs WHERE user_id=? AND id=?",
                         (user_id, job_id)).fetchone() is not None


def insert_job(user_id: str, job: dict):
    with conn() as c:
        c.execute(
            """INSERT OR IGNORE INTO jobs
               (user_id, id, site, title, company, location, remote, url,
                salary_text, description, date_posted, fingerprint)
               VALUES (:user_id, :id, :site, :title, :company, :location, :remote,
                       :url, :salary_text, :description, :date_posted, :fingerprint)""",
            # fingerprint defaults to None for callers that don't compute one
            # (existing direct-insert callers/tests predating cross-source
            # dedupe) — application/poll_user.py is the one caller that sets
            # it, via domain.fingerprint.compute, before calling insert_job.
            {**job, "user_id": user_id, "fingerprint": job.get("fingerprint")},
        )


def set_score(user_id: str, job_id: str, score: int, rationale: str, effort: str):
    with conn() as c:
        c.execute("UPDATE jobs SET score=?, rationale=?, effort=? "
                  "WHERE user_id=? AND id=?",
                  (score, rationale, effort, user_id, job_id))


def list_jobs(user_id: str, min_score: int = 0, limit: int = 500,
              q: str = "", tailored_only: bool = False) -> list[dict]:
    where = "user_id=? AND score >= ?"
    params: list = [user_id, min_score]
    if q:
        like = "%" + q.replace("\\", r"\\").replace("%", r"\%").replace("_", r"\_") + "%"
        where += (" AND (title LIKE ? ESCAPE '\\' OR company LIKE ? ESCAPE '\\'"
                  " OR location LIKE ? ESCAPE '\\')")
        params += [like, like, like]
    if tailored_only:
        where += (" AND (tailor_file IS NOT NULL OR EXISTS ("
                  "SELECT 1 FROM tailor_history h WHERE h.user_id = jobs.user_id"
                  " AND h.job_id = jobs.id AND h.kind = 'resume'))")
    params.append(limit)
    with conn() as c:
        return [dict(r) for r in c.execute(
            f"""SELECT id, site, title, company, location, remote, url,
                      salary_text, first_seen, score, rationale, notified,
                      tailor_status, tailor_file, cover_status, cover_file,
                      effort, date_posted
               FROM jobs WHERE {where}
               ORDER BY first_seen DESC LIMIT ?""",
            params).fetchall()]


def list_unscored(user_id: str) -> list[dict]:
    """Jobs that failed scoring (score=-1) or were never scored (score IS NULL)."""
    with conn() as c:
        return [dict(r) for r in c.execute(
            "SELECT * FROM jobs WHERE user_id=? AND (score IS NULL OR score < 0)",
            (user_id,)).fetchall()]


def mark_notified(user_id: str, job_id: str):
    with conn() as c:
        c.execute("UPDATE jobs SET notified=1 WHERE user_id=? AND id=?",
                  (user_id, job_id))


def get_job(user_id: str, job_id: str) -> dict | None:
    with conn() as c:
        row = c.execute("SELECT * FROM jobs WHERE user_id=? AND id=?",
                        (user_id, job_id)).fetchone()
        return dict(row) if row else None


def set_tailor_status(user_id: str, job_id: str, status: str,
                      filename: str | None = None, docx_filename: str | None = None):
    with conn() as c:
        if filename is not None:
            c.execute("UPDATE jobs SET tailor_status=?, tailor_file=?, "
                      "tailor_docx_file=? WHERE user_id=? AND id=?",
                      (status, filename, docx_filename, user_id, job_id))
        else:
            c.execute("UPDATE jobs SET tailor_status=? WHERE user_id=? AND id=?",
                      (status, user_id, job_id))


def set_cover_status(user_id: str, job_id: str, status: str,
                     filename: str | None = None, docx_filename: str | None = None):
    with conn() as c:
        if filename is not None:
            c.execute("UPDATE jobs SET cover_status=?, cover_file=?, "
                      "cover_docx_file=? WHERE user_id=? AND id=?",
                      (status, filename, docx_filename, user_id, job_id))
        else:
            c.execute("UPDATE jobs SET cover_status=? WHERE user_id=? AND id=?",
                      (status, user_id, job_id))


def list_all_for_user(user_id: str) -> list[dict]:
    """Every job row for this user, unfiltered by score — ExportAccount's
    full job dump and DeleteAccount's file-column scan (see
    domain.repositories.JobRepo.list_all_for_user)."""
    with conn() as c:
        return [dict(r) for r in c.execute(
            "SELECT * FROM jobs WHERE user_id=?", (user_id,)).fetchall()]


def delete_for_user(user_id: str):
    with conn() as c:
        c.execute("DELETE FROM jobs WHERE user_id=?", (user_id,))


def jobs_since(user_id: str, since_iso: str, min_score: int) -> list[dict]:
    """Scored jobs first seen strictly after `since_iso`, best score first —
    the daily digest window (see domain.repositories.JobRepo.jobs_since).
    `score >= ?` excludes NULL (unscored) rows on its own."""
    with conn() as c:
        return [dict(r) for r in c.execute(
            """SELECT * FROM jobs
               WHERE user_id=? AND first_seen > ? AND score >= ?
               ORDER BY score DESC, first_seen DESC""",
            (user_id, since_iso, min_score)).fetchall()]


def has_recent_fingerprint(user_id: str, fingerprint: str, days: int = 14) -> bool:
    with conn() as c:
        return c.execute(
            # fingerprint=? already excludes NULL rows (SQL NULL never
            # equals a non-NULL bound param).
            "SELECT 1 FROM jobs WHERE user_id=? AND fingerprint=? "
            "AND first_seen >= datetime('now', ?) LIMIT 1",
            (user_id, fingerprint, f"-{days} days")).fetchone() is not None


def stats_for_user(user_id: str, month_prefix: str) -> dict:
    """Lifetime and current-month counts of evaluated and notified jobs for
    one user, off the jobs table. `month_prefix` is 'YYYY-MM%' matched against
    first_seen (a 'YYYY-MM-DD HH:MM:SS' string) — a job is attributed to the
    month it was first seen, which is also when it was scored/notified (both
    happen in the same poll pass). "Evaluated" = score IS NOT NULL, i.e. the
    scorer ran, whether it produced a real 0-100 score or a -1 failure. Uses
    SUM(CASE...) rather than COUNT(...) FILTER so the one query runs unchanged
    on both SQLite and Postgres."""
    with conn() as c:
        row = c.execute(
            """SELECT
                 SUM(CASE WHEN score IS NOT NULL THEN 1 ELSE 0 END) AS eval_total,
                 SUM(CASE WHEN score IS NOT NULL AND first_seen LIKE ?
                          THEN 1 ELSE 0 END) AS eval_month,
                 SUM(CASE WHEN notified=1 THEN 1 ELSE 0 END) AS notif_total,
                 SUM(CASE WHEN notified=1 AND first_seen LIKE ?
                          THEN 1 ELSE 0 END) AS notif_month
               FROM jobs WHERE user_id=?""",
            (month_prefix, month_prefix, user_id)).fetchone()
    return {k: int(row[k] or 0) for k in
            ("eval_total", "eval_month", "notif_total", "notif_month")}


_JOB_FIELDS = (
    "user_id", "id", "site", "title", "company", "location", "remote", "url",
    "salary_text", "description", "first_seen", "score", "rationale",
    "notified", "tailor_status", "tailor_file", "tailor_docx_file",
    "cover_status", "cover_file", "cover_docx_file", "effort", "date_posted",
    "fingerprint")


def _to_job(row: dict, user_id: str | None = None) -> Job:
    """list_jobs's SELECT is user-scoped and doesn't return the user_id
    column, unlike get_job/list_unscored's SELECT * — pass it explicitly
    in that case."""
    fields = {f: row[f] for f in _JOB_FIELDS if f in row}
    if "user_id" not in fields:
        fields["user_id"] = user_id
    return Job(**fields)


class SqliteJobRepo:
    """Implements domain.repositories.JobRepo against the jobs table."""

    def is_seen(self, user_id: str, job_id: str) -> bool:
        return is_seen(user_id, job_id)

    def stats_for_user(self, user_id: str, month_prefix: str) -> dict:
        return stats_for_user(user_id, month_prefix)

    def insert_job(self, user_id: str, job: dict) -> None:
        insert_job(user_id, job)

    def set_score(self, user_id: str, job_id: str, score: int, rationale: str,
                 effort: str) -> None:
        set_score(user_id, job_id, score, rationale, effort)

    def list_jobs(self, user_id: str, min_score: int = 0, limit: int = 500,
                 q: str = "", tailored_only: bool = False) -> list[Job]:
        return [_to_job(r, user_id) for r in
                list_jobs(user_id, min_score, limit, q, tailored_only)]

    def list_unscored(self, user_id: str) -> list[Job]:
        return [_to_job(r) for r in list_unscored(user_id)]

    def mark_notified(self, user_id: str, job_id: str) -> None:
        mark_notified(user_id, job_id)

    def get_job(self, user_id: str, job_id: str) -> Job | None:
        row = get_job(user_id, job_id)
        return _to_job(row) if row else None

    def set_tailor_status(self, user_id: str, job_id: str, status: str,
                          filename: str | None = None,
                          docx_filename: str | None = None) -> None:
        set_tailor_status(user_id, job_id, status, filename, docx_filename)

    def set_cover_status(self, user_id: str, job_id: str, status: str,
                         filename: str | None = None,
                         docx_filename: str | None = None) -> None:
        set_cover_status(user_id, job_id, status, filename, docx_filename)

    def list_all_for_user(self, user_id: str) -> list[Job]:
        return [_to_job(r) for r in list_all_for_user(user_id)]

    def has_recent_fingerprint(self, user_id: str, fingerprint: str,
                               days: int = 14) -> bool:
        return has_recent_fingerprint(user_id, fingerprint, days)

    def jobs_since(self, user_id: str, since_iso: str,
                   min_score: int) -> list[Job]:
        return [_to_job(r) for r in jobs_since(user_id, since_iso, min_score)]

    def delete_for_user(self, user_id: str) -> None:
        delete_for_user(user_id)
