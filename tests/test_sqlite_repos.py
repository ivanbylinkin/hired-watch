"""Round-trip checks that the Sqlite*Repo classes in
jobwatch/infrastructure/sqlite/ actually implement their domain Protocols
against the real schema (fresh_db from conftest.py creates it via db.init()).

These repo classes aren't wired into the app yet (see jobwatch/db.py facade
docstring) — this file just proves Protocol conformance runs end to end.
"""
from jobwatch.domain.entities import Job, Profile, User, WaitlistEntry
from jobwatch.infrastructure.sqlite.jobs import SqliteJobRepo
from jobwatch.infrastructure.sqlite.profiles import SqliteProfileRepo
from jobwatch.infrastructure.sqlite.sessions import SqliteSessionRepo
from jobwatch.infrastructure.sqlite.stripe_events import SqliteStripeEventRepo
from jobwatch.infrastructure.sqlite.usage import SqliteUsageRepo
from jobwatch.infrastructure.sqlite.users import SqliteUserRepo
from jobwatch.infrastructure.sqlite.waitlist import SqliteWaitlistRepo


def test_user_repo_round_trip(fresh_db):
    repo = SqliteUserRepo()
    repo.create_user("u1", "Jane@Example.com", "hash123", "Jane Doe",
                      "jw-u1-abc", "u1.secret")

    user = repo.get_user("u1")
    assert isinstance(user, User)
    assert user.id == "u1"
    assert user.email == "jane@example.com"  # stored lowercased
    assert user.password_hash == "hash123"
    assert user.display_name == "Jane Doe"
    assert user.ntfy_topic == "jw-u1-abc"
    assert user.action_token == "u1.secret"
    assert user.email_confirmed_at is None

    by_email = repo.get_user_by_email("JANE@EXAMPLE.COM")
    assert by_email is not None
    assert by_email.id == "u1"

    repo.confirm_email("u1")
    assert repo.get_user("u1").email_confirmed_at is not None

    repo.set_openrouter_key("u1", "sk-or-abc", "hash-abc")
    assert repo.get_openrouter_key("u1") == "sk-or-abc"

    assert repo.get_user("nope") is None


def test_session_repo_round_trip(fresh_db):
    users = SqliteUserRepo()
    users.create_user("u2", "sam@example.com", "hash", "Sam", "jw-u2", "u2.tok")
    sessions = SqliteSessionRepo()

    sessions.create_session("tokhash1", "u2", "2999-01-01 00:00:00")
    live = sessions.get_session_user("tokhash1")
    assert isinstance(live, User)
    assert live.id == "u2"

    sessions.delete_session("tokhash1")
    assert sessions.get_session_user("tokhash1") is None


def test_profile_repo_round_trip(fresh_db):
    users = SqliteUserRepo()
    users.create_user("u3", "pat@example.com", "hash", "Pat", "jw-u3", "u3.tok")
    profiles = SqliteProfileRepo()

    prof = profiles.get_profile("u3")
    assert isinstance(prof, Profile)
    assert prof.user_id == "u3"
    assert prof.searches() == []

    profiles.save_profile("u3", {
        "notify_threshold": 80,
        "criteria": "python engineer",
        "effort_prompt": "be concise",
        "tailor_resume": True,
        "cover_letter": True,
        "score_with_resume": False,
        "max_resume_pages": 2,
        "cover_context": "I run a homelab on Whidbey Island.",
        "searches": [{"search_term": "python"}],
        "active": True,
    })
    updated = profiles.get_profile("u3")
    assert updated.notify_threshold == 80
    assert updated.criteria == "python engineer"
    assert updated.cover_context == "I run a homelab on Whidbey Island."
    assert [s.search_term for s in updated.searches()] == ["python"]


def test_job_repo_round_trip(fresh_db):
    users = SqliteUserRepo()
    users.create_user("u4", "alex@example.com", "hash", "Alex", "jw-u4", "u4.tok")
    jobs = SqliteJobRepo()

    job = {
        "id": "site:job-1", "site": "indeed", "title": "Engineer",
        "company": "Acme", "location": "Remote", "remote": 1,
        "url": "https://example.com/j/1", "salary_text": "$100k",
        "description": "Do engineering.", "date_posted": "2026-01-01",
    }
    jobs.insert_job("u4", job)
    assert jobs.is_seen("u4", "site:job-1")

    fetched = jobs.get_job("u4", "site:job-1")
    assert isinstance(fetched, Job)
    assert fetched.title == "Engineer"
    assert fetched.score is None

    jobs.set_score("u4", "site:job-1", 85, "great fit", "low")
    scored = jobs.get_job("u4", "site:job-1")
    assert scored.score == 85
    assert scored.rationale == "great fit"

    listed = jobs.list_jobs("u4", min_score=0)
    assert len(listed) == 1
    assert isinstance(listed[0], Job)


def test_usage_repo_limit_boundary(fresh_db):
    users = SqliteUserRepo()
    users.create_user("u5", "usage@example.com", "hash", "U", "jw-u5", "u5.tok")
    usage = SqliteUsageRepo()

    assert usage.bump_usage("u5", "tailor", limit=2) is True
    assert usage.bump_usage("u5", "tailor", limit=2) is True
    # third call would exceed the limit of 2 -> refused
    assert usage.bump_usage("u5", "tailor", limit=2) is False


def test_user_repo_billing_fields_round_trip(fresh_db):
    repo = SqliteUserRepo()
    repo.create_user("u6", "billing@example.com", "hash", "Bill", "jw-u6", "u6.tok")

    user = repo.get_user("u6")
    assert user.is_admin == 0
    assert user.plan == "none"
    assert user.stripe_customer_id is None
    assert user.stripe_subscription_id is None
    assert user.trial_ends_at is None
    assert user.current_period_end is None
    assert user.tos_accepted_at is None

    repo.link_stripe("u6", "cus_123", "sub_456")
    repo.set_plan("u6", "trialing", "2026-08-01 00:00:00", "2026-08-08 00:00:00")
    repo.set_admin("u6", True)
    repo.set_tos_accepted("u6")

    user = repo.get_user("u6")
    assert user.stripe_customer_id == "cus_123"
    assert user.stripe_subscription_id == "sub_456"
    assert user.plan == "trialing"
    assert user.trial_ends_at == "2026-08-01 00:00:00"
    assert user.current_period_end == "2026-08-08 00:00:00"
    assert user.is_admin == 1
    assert user.tos_accepted_at is not None

    repo.set_admin("u6", False)
    assert repo.get_user("u6").is_admin == 0


def test_user_repo_count_users(fresh_db):
    repo = SqliteUserRepo()
    assert repo.count_users() == 0
    repo.create_user("u7", "one@example.com", "hash", "One", "jw-u7", "u7.tok")
    assert repo.count_users() == 1
    repo.create_user("u8", "two@example.com", "hash", "Two", "jw-u8", "u8.tok")
    assert repo.count_users() == 2


def test_waitlist_repo_round_trip(fresh_db):
    repo = SqliteWaitlistRepo()
    assert repo.get("wait@example.com") is None
    assert repo.list_all() == []

    repo.add("Wait@Example.com")
    entry = repo.get("wait@example.com")
    assert isinstance(entry, WaitlistEntry)
    assert entry.email == "wait@example.com"  # stored lowercased
    assert entry.invited_at is None
    assert entry.invite_token_hash is None

    # adding the same email again is a no-op (email is the primary key)
    repo.add("wait@example.com")
    assert len(repo.list_all()) == 1

    repo.mark_invited("wait@example.com", "tokhash-abc")
    invited = repo.get("wait@example.com")
    assert invited.invited_at is not None
    assert invited.invite_token_hash == "tokhash-abc"

    repo.remove("wait@example.com")
    assert repo.get("wait@example.com") is None
    assert repo.list_all() == []


def test_stripe_event_repo_idempotency(fresh_db):
    repo = SqliteStripeEventRepo()
    assert repo.record("evt_1") is True
    # replay of the same event id must be detected and skipped
    assert repo.record("evt_1") is False
    # a different event id is still new
    assert repo.record("evt_2") is True
