"""Repo-contract tests run against BOTH backends.

The same test body runs on SQLite (always) and Postgres (only when
TEST_DATABASE_URL points at a reachable server — set it in CI to a throwaway
Postgres; skipped otherwise so the default `pytest` stays green everywhere).
This is what proves the Postgres path is equivalent before flipping
USE_LEGACY_DB. Also covers the self-verifying migration script end-to-end.
"""
import os

import pytest

from jobwatch.container import config
from jobwatch.infrastructure import db
from jobwatch.infrastructure.sqlite.email_tokens import SqliteEmailTokenRepo
from jobwatch.infrastructure.sqlite.jobs import SqliteJobRepo
from jobwatch.infrastructure.sqlite.poll_state import SqlitePollStateRepo
from jobwatch.infrastructure.sqlite.profiles import SqliteProfileRepo
from jobwatch.infrastructure.sqlite.sessions import SqliteSessionRepo
from jobwatch.infrastructure.sqlite.stripe_events import SqliteStripeEventRepo
from jobwatch.infrastructure.sqlite.tailor_history import SqliteTailorHistoryRepo
from jobwatch.infrastructure.sqlite.usage import SqliteUsageRepo
from jobwatch.infrastructure.sqlite.users import SqliteUserRepo
from jobwatch.infrastructure.sqlite.waitlist import SqliteWaitlistRepo

TEST_PG_URL = os.environ.get("TEST_DATABASE_URL")


def _reset_pg(url):
    import psycopg
    with psycopg.connect(url, autocommit=True) as c:
        c.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")


@pytest.fixture(params=["sqlite", "postgres"])
def backend(request, tmp_path, monkeypatch):
    """Point db.py at a clean instance of each backend for one test."""
    if request.param == "sqlite":
        from jobwatch.infrastructure.sqlite import connection as sc
        monkeypatch.setattr(config, "USE_LEGACY_DB", True)
        monkeypatch.setattr(sc, "DB_PATH", str(tmp_path / "t.db"))
    else:
        if not TEST_PG_URL:
            pytest.skip("TEST_DATABASE_URL not set — skipping Postgres arm")
        monkeypatch.setattr(config, "USE_LEGACY_DB", False)
        monkeypatch.setattr(config, "DATABASE_URL", TEST_PG_URL)
        _reset_pg(TEST_PG_URL)
    db.init()
    return request.param


def _make_profile_fields():
    return {"notify_threshold": 80, "criteria": "python", "effort_prompt": "",
            "tailor_resume": True, "cover_letter": False,
            "score_with_resume": False, "max_resume_pages": 1,
            "email_digest": None, "searches": [{"q": "dev"}], "active": True}


def test_users_and_profiles(backend):
    users = SqliteUserRepo()
    users.create_user("u1", "A@X.com", "hash", "Jane", "topic", "tok")
    u = users.get_user_by_email("a@x.com")
    assert u and u.email == "a@x.com"
    users.confirm_email("u1")
    users.set_admin("u1", True)
    assert users.get_user("u1").is_admin == 1
    assert users.count_users() == 1

    profiles = SqliteProfileRepo()
    profiles.save_profile("u1", _make_profile_fields())
    profiles.save_resume_md("u1", "# resume")
    got = profiles.get_profile("u1")
    assert "dev" in got.searches_json
    assert profiles.get_resume_md("u1") == "# resume"
    pollable = profiles.list_pollable_profiles()
    assert len(pollable) == 1 and pollable[0].email == "a@x.com"


def test_jobs_insert_ignore_search_fingerprint(backend):
    users = SqliteUserRepo()
    users.create_user("u1", "a@x.com", "h", "J", "t", "k")
    jobs = SqliteJobRepo()
    base = {"site": "s", "company": "Acme", "location": "NYC", "remote": 1,
            "url": "http://j", "salary_text": "", "description": "d",
            "date_posted": None}
    jobs.insert_job("u1", {**base, "id": "s:1", "title": "Python Dev",
                           "fingerprint": "fp1"})
    # duplicate id is ignored (INSERT OR IGNORE), original row kept
    jobs.insert_job("u1", {**base, "id": "s:1", "title": "DUP",
                           "fingerprint": "fp1"})
    jobs.set_score("u1", "s:1", 90, "great", "low")
    # case-insensitive search (SQLite LIKE / Postgres ILIKE)
    res = jobs.list_jobs("u1", min_score=0, q="python")
    assert len(res) == 1 and res[0].title == "Python Dev"
    assert jobs.has_recent_fingerprint("u1", "fp1", days=14) is True
    assert jobs.has_recent_fingerprint("u1", "nope", days=14) is False


def test_usage_and_rate_limits_are_atomic(backend):
    users = SqliteUserRepo()
    users.create_user("u1", "a@x.com", "h", "J", "t", "k")
    usage = SqliteUsageRepo()
    assert usage.bump_usage("u1", "tailor", 2) is True
    assert usage.bump_usage("u1", "tailor", 2) is True
    assert usage.bump_usage("u1", "tailor", 2) is False


def test_poll_state_kv_and_status(backend):
    ps = SqlitePollStateRepo()
    ps.set_cycle_state({"state": "running"})
    assert ps.get_cycle_state() == {"state": "running"}
    ps.set_user_status("u1", {"done": 3})
    assert ps.load_all_user_status() == {"u1": {"done": 3}}
    ps.write_health_probe()


def test_sessions_tokens_history_idempotency(backend):
    users = SqliteUserRepo()
    users.create_user("u1", "a@x.com", "h", "J", "t", "k")
    sess = SqliteSessionRepo()
    sess.create_session("th1", "u1", "2999-01-01 00:00:00")
    assert sess.get_session_user("th1").id == "u1"

    et = SqliteEmailTokenRepo()
    et.create_email_token("et1", "u1", "confirm", "2999-01-01 00:00:00")
    assert et.consume_email_token("et1", "confirm") == "u1"
    assert et.consume_email_token("et1", "confirm") is None  # single-use

    th = SqliteTailorHistoryRepo()
    th.add_tailor_result("u1", "s:1", "a.pdf", "a.docx", "resume")
    assert th.pdf_owner("a.pdf") == "u1"
    assert isinstance(th.list_for_user("u1")[0].id, int)

    se = SqliteStripeEventRepo()
    assert se.record("evt_1") is True
    assert se.record("evt_1") is False  # idempotent

    SqliteWaitlistRepo().add("W@x.com")
    SqliteWaitlistRepo().add("w@x.com")
    assert len(SqliteWaitlistRepo().list_all()) == 1

    sess.prune_expired()  # datetime('now') comparison on both tables


# --------------------------------------------------------------- migration
@pytest.mark.skipif(not TEST_PG_URL, reason="TEST_DATABASE_URL not set")
def test_migration_copies_and_verifies(tmp_path, monkeypatch):
    from jobwatch.infrastructure.sqlite import connection as sc
    # Build a SQLite db via the legacy backend.
    monkeypatch.setattr(config, "USE_LEGACY_DB", True)
    monkeypatch.setattr(config, "DB_PATH", str(tmp_path / "src.db"))
    monkeypatch.setattr(sc, "DB_PATH", str(tmp_path / "src.db"))
    db.init()
    users = SqliteUserRepo()
    for i in range(3):
        users.create_user(f"u{i}", f"u{i}@x.com", "h", f"N{i}", f"t{i}", f"k{i}")
    jobs = SqliteJobRepo()
    jobs.insert_job("u0", {"id": "s:1", "site": "s", "title": "Dev",
        "company": "C", "location": "L", "remote": 0, "url": "u",
        "salary_text": "", "description": "d", "date_posted": None,
        "fingerprint": "fp"})
    SqliteTailorHistoryRepo().add_tailor_result("u0", "s:1", "a.pdf", None, "resume")

    _reset_pg(TEST_PG_URL)
    monkeypatch.setattr(config, "DATABASE_URL", TEST_PG_URL)
    from scripts import migrate_to_postgres as m
    assert m.main() == 0  # clean copy verifies

    # induce a mismatch on a leaf table → verify() must catch it
    import psycopg
    with psycopg.connect(TEST_PG_URL, autocommit=True) as c:
        c.execute("DELETE FROM jobs WHERE id='s:1' AND user_id='u0'")
    sq = m._open_sqlite()
    pg = psycopg.connect(TEST_PG_URL)
    try:
        ok, detail = m.verify(sq, pg, "jobs")
        assert ok is False, detail
    finally:
        sq.close()
        pg.close()
