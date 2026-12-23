"""The /admin panel (Phase E): seeding, require_admin's 404-not-403 shape,
the user-table use case, and every mutating action (disable/enable/comp/
delete/waitlist invite+remove), plus the self-guard rails.
"""
import pytest
from fastapi.testclient import TestClient

from jobwatch import app as app_module
from jobwatch import application
from jobwatch.container import config, wiring
from jobwatch.infrastructure import resend_email
from jobwatch.infrastructure.sqlite import users as users_repo

from .conftest import INVITE_CODE

@pytest.fixture()
def billing_on(monkeypatch):
    """Same pattern as test_gating.py's fixture — billing "on" without
    touching os.environ, still backed by the real wiring.users repo and the
    real per-tier limits (wiring.TIER_LIMITS)."""
    monkeypatch.setattr(config, "BILLING_ENABLED", True)
    real_get_entitlement = application.GetEntitlement(
        wiring.users, True, wiring.TIER_LIMITS)
    monkeypatch.setattr(wiring, "get_entitlement", real_get_entitlement)
    return real_get_entitlement


@pytest.fixture()
def invite_emails(monkeypatch):
    sent = []

    def fake_invite(email, link):
        sent.append((email, link))
        return True

    monkeypatch.setattr(resend_email, "send_waitlist_invite", fake_invite)
    return sent


def _second_user(client, sent_emails, email="second@example.com"):
    """Sign up, confirm, and log in a second account on its own TestClient
    (own cookie jar) sharing the same app/db as `client` — needed for tests
    that check the *target* user's own session/status, not the admin's."""
    other = TestClient(app_module.app)
    resp = other.post("/signup", data={
        "display_name": "Second User", "email": email,
        "password": "supersecretpassword", "invite": INVITE_CODE,
    })
    assert resp.status_code == 200, resp.text
    token = sent_emails["confirm"][-1][1]
    resp = other.get(f"/confirm?token={token}")
    assert resp.status_code == 200
    user = users_repo.get_user_by_email(email)
    return other, user


# ------------------------------------------------------------------- seeding

def test_seed_admins_flips_confirmed_user(auth_client, monkeypatch):
    _client, user, _pw = auth_client
    assert not user["is_admin"]
    monkeypatch.setattr(config, "ADMIN_EMAILS", [user["email"]])
    wiring.seed_admins()
    assert users_repo.get_user(user["id"])["is_admin"]


def test_seed_admins_skips_unconfirmed_and_unknown(monkeypatch, client, sent_emails):
    # unconfirmed: signup but never /confirm
    client.post("/signup", data={
        "display_name": "Unconfirmed", "email": "unconfirmed@example.com",
        "password": "supersecretpassword", "invite": INVITE_CODE,
    })
    monkeypatch.setattr(config, "ADMIN_EMAILS",
                        ["unconfirmed@example.com", "nosuchuser@example.com"])
    wiring.seed_admins()  # must not raise
    row = users_repo.get_user_by_email("unconfirmed@example.com")
    assert not row["is_admin"]


def test_seed_admins_is_idempotent(auth_client, monkeypatch):
    _client, user, _pw = auth_client
    monkeypatch.setattr(config, "ADMIN_EMAILS", [user["email"]])
    wiring.seed_admins()
    wiring.seed_admins()  # second boot: no-op, no error
    assert users_repo.get_user(user["id"])["is_admin"]


# --------------------------------------------------------------- require_admin

def test_admin_get_requires_login_redirects(client):
    resp = client.get("/admin", follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"].startswith("/login")


def test_admin_get_non_admin_is_404_not_403(auth_client):
    client, user, _pw = auth_client
    assert not user["is_admin"]
    resp = client.get("/admin")
    assert resp.status_code == 404


# -------------------------------------------------------------------- listing

def test_admin_sees_table_with_both_fixture_users(auth_client, sent_emails):
    client, admin, _pw = auth_client
    users_repo.set_admin(admin["id"], True)
    _other_client, other = _second_user(client, sent_emails)

    resp = client.get("/admin")
    assert resp.status_code == 200
    assert admin["email"] in resp.text
    assert other["email"] in resp.text


def test_list_users_admin_spend_is_dash_when_credit_disabled(auth_client):
    """Credit-cap feature is off by default in tests (no
    OPENROUTER_MANAGEMENT_KEY) — every row's spend must come back None,
    which admin_ui renders as "-"."""
    _client, admin, _pw = auth_client
    users_repo.set_admin(admin["id"], True)
    rows = wiring.list_users_admin.execute(include_spend=True)
    assert rows
    assert all(r.spend is None for r in rows)


def test_list_users_admin_reports_economics(auth_client, monkeypatch):
    """The per-user stats panel: lifetime + month counts off jobs/tailor_
    history, a cost snapshot, and margin = plan revenue - cost. Free plan
    (price 0) makes the arithmetic exact and independent of Stripe config."""
    from datetime import datetime, timezone

    from jobwatch.infrastructure.sqlite import cost_history as cost_repo
    from jobwatch.infrastructure.sqlite import jobs as jobs_repo
    from jobwatch.infrastructure.sqlite import tailor_history as th_repo

    _client, admin, _pw = auth_client
    users_repo.set_admin(admin["id"], True)
    uid = admin["id"]
    month = datetime.now(timezone.utc).strftime("%Y-%m")

    # two evaluated jobs (one notified), inserted this month (first_seen=now)
    for jid, score, notified in (("a:1", 80, 1), ("a:2", 40, 0)):
        jobs_repo.insert_job(uid, {
            "id": jid, "site": "a", "title": "t", "company": "c",
            "location": "x", "remote": 0, "url": "u", "salary_text": "",
            "description": "", "date_posted": None})
        jobs_repo.set_score(uid, jid, score, "r", "low")
    jobs_repo.mark_notified(uid, "a:1")
    # one résumé + one cover letter generated
    th_repo.add_tailor_result(uid, "a:1", "r.pdf", None, kind="resume")
    th_repo.add_tailor_result(uid, "a:1", "c.pdf", None, kind="cover")

    rows = wiring.list_users_admin.execute(include_spend=True)
    me = next(r for r in rows if r.id == uid)
    s = me.stats
    assert s is not None
    assert (s.evaluated_total, s.evaluated_month) == (2, 2)
    assert (s.notified_total, s.notified_month) == (1, 1)
    assert (s.tailored_resumes_total, s.tailored_resumes_month) == (1, 1)
    assert (s.cover_letters_total, s.cover_letters_month) == (1, 1)
    # credit feature off in tests -> cost 0 -> margin == revenue
    assert s.cost_month == 0.0 and s.cost_lifetime == 0.0
    assert s.margin_month == s.revenue_month
    assert s.margin_lifetime == s.revenue_lifetime
    # the current month was snapshotted, so lifetime cost read it back
    assert cost_repo.total_for_user(uid) == 0.0
    # the rendered page carries the expandable panel + its metric labels
    page = _client.get("/admin").text
    assert "Evaluated jobs" in page
    assert "Notified jobs" in page
    assert 'class="econ-panel"' in page
    assert "togEcon" in page


def test_list_users_admin_reports_poll_cadence(auth_client):
    """polls/day + interval are computed from poll_schedule (bounded by the
    POLL_MIN/MAX config), and a never-polled user carries last_poll_at None."""
    _client, admin, _pw = auth_client
    users_repo.set_admin(admin["id"], True)
    rows = wiring.list_users_admin.execute()
    me = next(r for r in rows if r.id == admin["id"])
    assert config.POLL_MIN_PER_DAY <= me.polls_per_day <= config.POLL_MAX_PER_DAY
    assert me.interval_minutes == 1440 // me.polls_per_day
    assert me.last_poll_at is None  # fixture user has never polled
    # Regression: the admin use case must be wired with the real cadence
    # target/cap, not a positional mixup that fed it POLL_MAX_PER_DAY as the
    # target and floored every user's displayed polls/day. See wiring.py.
    assert wiring.list_users_admin._target == config.POLL_TARGET_JOBS_PER_DAY
    assert wiring.list_users_admin._jobs_per_poll_cap == config.JOBS_PER_POLL_CAP


# ----------------------------------------------------------------- run poll

def test_admin_poll_user_kicks_off(auth_client, sent_emails, monkeypatch):
    client, admin, _pw = auth_client
    users_repo.set_admin(admin["id"], True)
    _other_client, other = _second_user(client, sent_emails)

    called = []
    monkeypatch.setattr(wiring.poll_user_now, "execute", lambda uid: called.append(uid))

    resp = client.post(f"/admin/users/{other['id']}/poll", follow_redirects=False)
    assert resp.status_code == 303
    assert "error" not in resp.headers["location"]
    assert called == [other["id"]]


def test_admin_poll_run_kicks_off_cycle(auth_client, monkeypatch):
    client, admin, _pw = auth_client
    users_repo.set_admin(admin["id"], True)

    from jobwatch.presentation.http import admin_routes
    called = []
    monkeypatch.setattr(admin_routes, "_guarded_poll", lambda: called.append(True))

    resp = client.post("/admin/poll/run", follow_redirects=False)
    assert resp.status_code == 303
    assert called == [True]


# ---------------------------------------------------------------- disable/enable

def test_admin_disable_kills_target_session_and_flips_is_active(
        auth_client, sent_emails):
    client, admin, _pw = auth_client
    users_repo.set_admin(admin["id"], True)
    other_client, other = _second_user(client, sent_emails)

    assert other_client.get("/status").status_code == 200

    resp = client.post(f"/admin/users/{other['id']}/disable", follow_redirects=False)
    assert resp.status_code == 303

    assert users_repo.get_user(other["id"])["is_active"] == 0
    # the target's live session is dead immediately, not just future logins
    assert other_client.get("/status").status_code == 401


def test_admin_enable_restores_access(auth_client, sent_emails):
    client, admin, _pw = auth_client
    users_repo.set_admin(admin["id"], True)
    other_client, other = _second_user(client, sent_emails)
    client.post(f"/admin/users/{other['id']}/disable")
    assert users_repo.get_user(other["id"])["is_active"] == 0

    client.post(f"/admin/users/{other['id']}/enable")
    assert users_repo.get_user(other["id"])["is_active"] == 1
    # a fresh login now succeeds again (old session was killed on disable,
    # enabling doesn't resurrect it — only new logins)
    resp = other_client.post("/login", data={
        "email": other["email"], "password": "supersecretpassword"})
    assert resp.status_code == 200


def test_admin_cannot_disable_self(auth_client):
    client, admin, _pw = auth_client
    users_repo.set_admin(admin["id"], True)

    resp = client.post(f"/admin/users/{admin['id']}/disable", follow_redirects=False)
    assert resp.status_code == 303
    assert "error" in resp.headers["location"]
    assert users_repo.get_user(admin["id"])["is_active"] == 1
    # admin's own session survives
    assert client.get("/status").status_code == 200


# ------------------------------------------------------------------------- comp

def test_admin_comp_sets_plan_and_activates_entitlement(
        auth_client, sent_emails, billing_on):
    client, admin, _pw = auth_client
    users_repo.set_admin(admin["id"], True)
    other_client, other = _second_user(client, sent_emails)

    client.post(f"/admin/users/{other['id']}/comp")

    row = users_repo.get_user(other["id"])
    assert row["plan"] == "comped"
    ent = wiring.get_entitlement.execute(other["id"])
    assert ent.active


# ----------------------------------------------------------------------- delete

def test_admin_delete_force_removes_user(auth_client, sent_emails):
    client, admin, _pw = auth_client
    users_repo.set_admin(admin["id"], True)
    other_client, other = _second_user(client, sent_emails)

    resp = client.post(f"/admin/users/{other['id']}/delete", follow_redirects=False)
    assert resp.status_code == 303
    assert "error" not in resp.headers["location"]

    assert users_repo.get_user(other["id"]) is None
    assert other_client.get("/status").status_code == 401


def test_admin_cannot_delete_self(auth_client):
    client, admin, _pw = auth_client
    users_repo.set_admin(admin["id"], True)

    resp = client.post(f"/admin/users/{admin['id']}/delete", follow_redirects=False)
    assert resp.status_code == 303
    assert "error" in resp.headers["location"]
    assert users_repo.get_user(admin["id"]) is not None


# --------------------------------------------------------------------- waitlist

def test_admin_waitlist_invite_sets_invited_at_and_sends_email(
        auth_client, invite_emails):
    client, admin, _pw = auth_client
    users_repo.set_admin(admin["id"], True)
    wiring.waitlist.add("hopeful@example.com")

    resp = client.post("/admin/waitlist/invite",
                       data={"email": "hopeful@example.com"},
                       follow_redirects=False)
    assert resp.status_code == 303

    entry = wiring.waitlist.get("hopeful@example.com")
    assert entry.invited_at is not None
    assert entry.invite_token_hash
    assert len(invite_emails) == 1
    assert invite_emails[0][0] == "hopeful@example.com"


def test_admin_waitlist_remove(auth_client, invite_emails):
    client, admin, _pw = auth_client
    users_repo.set_admin(admin["id"], True)
    wiring.waitlist.add("gone@example.com")

    resp = client.post("/admin/waitlist/remove", data={"email": "gone@example.com"})
    assert resp.status_code == 200
    assert wiring.waitlist.get("gone@example.com") is None


# ------------------------------------------------------------- invite wave

def test_admin_set_wave_persists_and_normalizes_to_utc(auth_client):
    client, admin, _pw = auth_client
    users_repo.set_admin(admin["id"], True)

    resp = client.post("/admin/waitlist/wave",
                       data={"next_wave_at": "2026-08-01T09:00",
                             "spots": "12", "note": "First cohort"},
                       follow_redirects=False)
    assert resp.status_code == 303
    kv = wiring.poll_state.get_kv("waitlist_wave")
    assert kv["next_wave_at"] == "2026-08-01T09:00:00Z"  # datetime-local -> UTC ISO
    assert kv["spots"] == 12 and kv["note"] == "First cohort"
    # (the countdown then rendering on the public waitlist page is covered by
    # test_waitlist.test_waitlist_page_shows_countdown_when_wave_set)


def test_admin_clear_wave(auth_client):
    client, admin, _pw = auth_client
    users_repo.set_admin(admin["id"], True)
    wiring.poll_state.set_kv("waitlist_wave",
                             {"next_wave_at": "2026-08-01T09:00:00Z"})

    resp = client.post("/admin/waitlist/wave", data={"next_wave_at": ""},
                       follow_redirects=False)
    assert resp.status_code == 303
    assert wiring.poll_state.get_kv("waitlist_wave") == {}


# ------------------------------------------------- pollable-reason / cadence

def _profile(**kw):
    from jobwatch.domain.entities import Profile
    return Profile(user_id="u1", **kw)


def _user(**kw):
    from jobwatch.domain.entities import User
    kw.setdefault("email_confirmed_at", "2026-01-01T00:00:00")
    return User(id="u1", email="a@b.co", password_hash="x", **kw)


@pytest.mark.parametrize("user_kw,prof_kw,expect", [
    # Fully pollable -> no reason.
    (dict(), dict(criteria="devops", searches_json='[{"search_term":"x"}]'), ""),
    (dict(is_active=0), dict(), "account disabled"),
    (dict(email_confirmed_at=None), dict(), "email unconfirmed"),
    (dict(), dict(active=0, criteria="x", searches_json='[{"search_term":"x"}]'),
     "polling off (profile)"),
    # The real-world bug: profile exists, is active, has criteria, but no
    # searches -> excluded from the cycle while the cadence column would read
    # "12/day due now".
    (dict(), dict(criteria="x", searches_json="[]"), "no searches"),
    (dict(), dict(criteria="", searches_json='[{"search_term":"x"}]'), "no criteria"),
])
def test_not_pollable_reason(user_kw, prof_kw, expect):
    from jobwatch.domain.poll_eligibility import not_pollable_reason
    assert not_pollable_reason(_user(**user_kw), _profile(**prof_kw)) == expect


def test_not_pollable_reason_no_profile():
    from jobwatch.domain.poll_eligibility import not_pollable_reason
    assert not_pollable_reason(_user(), None) == "no profile"


def test_next_poll_str_shows_exclusion_over_due_now():
    """A user the cycle excludes must not read a cadence — the reason wins over
    "due now", even with a never-polled (None last_poll_at) profile."""
    from jobwatch.presentation.html.admin_ui import _next_poll_str
    assert _next_poll_str(None, 120, None, "no searches") == \
        "not polling &middot; no searches"


def test_next_poll_str_shows_skip_window():
    from datetime import datetime, timedelta
    from jobwatch.presentation.html.admin_ui import _next_poll_str
    future = (datetime.now() + timedelta(hours=3)).isoformat(timespec="seconds")
    assert _next_poll_str("2026-01-01T00:00:00", 120, future).startswith("skipping")


def _make_pollable(user_id):
    """Give a confirmed user a profile the poll cycle accepts: active, with a
    search and criteria (matches list_pollable_profiles' filter)."""
    wiring.profiles.save_profile(user_id, {
        "notify_threshold": 70, "criteria": "devops roles", "effort_prompt": "",
        "tailor_resume": 0, "cover_letter": 0, "score_with_resume": 0,
        "max_resume_pages": 1, "searches": [{"search_term": "devops"}],
        "active": 1,
    })


def test_admin_reason_empty_for_pollable_user(auth_client, sent_emails):
    """A fully-configured user is in list_pollable_profiles, so the admin row
    carries no exclusion reason and the Next-poll column shows a cadence."""
    client, admin, _pw = auth_client
    users_repo.set_admin(admin["id"], True)
    _oc, other = _second_user(client, sent_emails)
    _make_pollable(other["id"])
    row = next(r for r in wiring.list_users_admin.execute() if r.id == other["id"])
    assert row.not_pollable_reason == ""


def test_admin_reason_names_no_searches(auth_client, sent_emails):
    """A confirmed, active user with the default empty-searches profile is
    dropped by the cycle — the admin row must say so, not show a bogus
    cadence. This is the exact bug: they'd otherwise read "12/day · due now"
    forever (empty searches -> per_poll 1 -> clamped to the tier ceiling)."""
    client, admin, _pw = auth_client
    users_repo.set_admin(admin["id"], True)
    _oc, other = _second_user(client, sent_emails, email="nosrch@example.com")
    # default profile from signup has searches_json '[]'
    row = next(r for r in wiring.list_users_admin.execute() if r.id == other["id"])
    assert row.not_pollable_reason == "no searches"


def test_admin_routes_require_admin(client):
    """Anonymous POSTs to every admin mutation route redirect to login, same
    as the GET — none of them are reachable without a session at all."""
    for path in ("/admin/users/x/disable", "/admin/users/x/enable",
                "/admin/users/x/comp", "/admin/users/x/delete",
                "/admin/users/x/poll", "/admin/poll/run",
                "/admin/waitlist/invite", "/admin/waitlist/remove"):
        resp = client.post(path, follow_redirects=False)
        assert resp.status_code == 303, path
        assert resp.headers["location"].startswith("/login")
