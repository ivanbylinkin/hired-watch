"""Per-user search/scoring/tailoring settings (profiles table).

See db.py facade + domain.repositories.ProfileRepo.
"""
import json
from datetime import datetime

from ...domain import poll_skip
from ...domain.entities import Profile
from ..db import conn


def get_profile(user_id: str) -> dict | None:
    with conn() as c:
        row = c.execute("SELECT * FROM profiles WHERE user_id=?",
                        (user_id,)).fetchone()
        if not row:
            return None
        prof = dict(row)
        prof["searches"] = json.loads(prof.pop("searches_json") or "[]")
        return prof


def save_profile(user_id: str, fields: dict):
    # email_digest is tri-state: absent/None = auto (stored NULL), else 1/0.
    email_digest = fields.get("email_digest")
    with conn() as c:
        c.execute(
            """UPDATE profiles SET notify_threshold=?, criteria=?, effort_prompt=?,
                   tailor_resume=?, cover_letter=?, score_with_resume=?,
                   max_resume_pages=?, cover_context=?, email_digest=?,
                   searches_json=?, active=?, updated_at=datetime('now')
               WHERE user_id=?""",
            (int(fields["notify_threshold"]), fields["criteria"],
             fields["effort_prompt"], int(bool(fields["tailor_resume"])),
             int(bool(fields.get("cover_letter"))),
             int(bool(fields.get("score_with_resume"))),
             int(fields.get("max_resume_pages", 1)),
             fields.get("cover_context", ""),
             None if email_digest is None else int(bool(email_digest)),
             json.dumps(fields["searches"]), int(bool(fields["active"])),
             user_id))


def get_resume_md(user_id: str) -> str:
    with conn() as c:
        row = c.execute("SELECT resume_md FROM profiles WHERE user_id=?",
                        (user_id,)).fetchone()
        return row["resume_md"] if row else ""


def save_resume_md(user_id: str, markdown: str):
    with conn() as c:
        c.execute("UPDATE profiles SET resume_md=?, updated_at=datetime('now') "
                  "WHERE user_id=?", (markdown, user_id))


def list_pollable_profiles(include_skipped: bool = False) -> list[dict]:
    """Users the poll loop should search for: confirmed, active, with searches.

    Scheduled cycles drop users inside an active skip window (poll_skip_until
    in the future); an admin "run now" passes include_skipped=True so it works
    while they are skipping. The skip window is compared in Python (not SQL) so
    the same code path holds for both DB backends — see domain/poll_skip.py."""
    with conn() as c:
        rows = c.execute(
            """SELECT u.id AS user_id, u.email, u.display_name, u.ntfy_topic,
                      u.action_token, p.notify_threshold, p.criteria,
                      p.effort_prompt, p.tailor_resume, p.cover_letter,
                      p.score_with_resume, p.resume_md, p.searches_json,
                      COALESCE(p.scrape_cursor, 0) AS scrape_cursor,
                      p.last_poll_at, p.poll_skip_until
               FROM users u JOIN profiles p ON p.user_id = u.id
               WHERE u.is_active=1 AND u.email_confirmed_at IS NOT NULL
                 AND p.active=1 AND p.searches_json != '[]'
                 AND p.criteria != ''""").fetchall()
    now = datetime.now()
    out = []
    for r in rows:
        prof = dict(r)
        if not include_skipped and poll_skip.is_skipped(prof.get("poll_skip_until"), now):
            continue
        prof["searches"] = json.loads(prof.pop("searches_json") or "[]")
        out.append(prof)
    return out


def set_scrape_cursor(user_id: str, i: int):
    """Next search index the round-robin scraper starts from (see poller)."""
    with conn() as c:
        c.execute("UPDATE profiles SET scrape_cursor=? WHERE user_id=?",
                  (i, user_id))


def set_last_poll_at(user_id: str, iso_ts: str):
    """Stamp the last completed poll for per-user cadence (poll_schedule.py)."""
    with conn() as c:
        c.execute("UPDATE profiles SET last_poll_at=? WHERE user_id=?",
                  (iso_ts, user_id))


def set_poll_skip_until(user_id: str, iso_ts: str | None):
    with conn() as c:
        c.execute("UPDATE profiles SET poll_skip_until=? WHERE user_id=?",
                  (iso_ts, user_id))


def get_poll_skip_until(user_id: str) -> str | None:
    with conn() as c:
        row = c.execute("SELECT poll_skip_until FROM profiles WHERE user_id=?",
                        (user_id,)).fetchone()
        return row["poll_skip_until"] if row else None


def set_ntfy_verified(user_id: str):
    """Stamp the last successful ntfy test — see ProfileRepo.set_ntfy_verified."""
    with conn() as c:
        c.execute("UPDATE profiles SET ntfy_verified_at=datetime('now') "
                  "WHERE user_id=?", (user_id,))


def delete_for_user(user_id: str):
    with conn() as c:
        c.execute("DELETE FROM profiles WHERE user_id=?", (user_id,))


def _to_profile(row: dict) -> Profile:
    """row is the dict shape get_profile/list_pollable_profiles return, i.e.
    already popped searches_json -> searches. Profile keeps searches_json,
    so re-serialize the parsed list back for the entity's field."""
    row = dict(row)
    searches = row.pop("searches", None)
    if searches is not None and "searches_json" not in row:
        row["searches_json"] = json.dumps(searches)
    return Profile(**{f: row.get(f) for f in (
        "user_id", "notify_threshold", "criteria", "effort_prompt",
        "tailor_resume", "cover_letter", "score_with_resume",
        "max_resume_pages", "resume_md", "cover_context", "searches_json", "active",
        "poll_skip_until", "scrape_cursor", "last_poll_at", "ntfy_verified_at",
        "email_digest", "updated_at",
        # only present on list_pollable_profiles' users-JOIN rows — see
        # domain.entities.Profile's docstring
        "email", "display_name", "ntfy_topic", "action_token") if f in row})


class SqliteProfileRepo:
    """Implements domain.repositories.ProfileRepo against the profiles table."""

    def get_profile(self, user_id: str) -> Profile | None:
        row = get_profile(user_id)
        return _to_profile(row) if row else None

    def save_profile(self, user_id: str, fields: dict) -> None:
        save_profile(user_id, fields)

    def get_resume_md(self, user_id: str) -> str:
        return get_resume_md(user_id)

    def save_resume_md(self, user_id: str, markdown: str) -> None:
        save_resume_md(user_id, markdown)

    def list_pollable_profiles(self, include_skipped: bool = False) -> list[Profile]:
        return [_to_profile(r) for r in list_pollable_profiles(include_skipped)]

    def set_scrape_cursor(self, user_id: str, i: int) -> None:
        set_scrape_cursor(user_id, i)

    def set_last_poll_at(self, user_id: str, iso_ts: str) -> None:
        set_last_poll_at(user_id, iso_ts)

    def set_poll_skip_until(self, user_id: str, iso_ts: str | None) -> None:
        set_poll_skip_until(user_id, iso_ts)

    def get_poll_skip_until(self, user_id: str) -> str | None:
        return get_poll_skip_until(user_id)

    def set_ntfy_verified(self, user_id: str) -> None:
        set_ntfy_verified(user_id)

    def delete_for_user(self, user_id: str) -> None:
        delete_for_user(user_id)
