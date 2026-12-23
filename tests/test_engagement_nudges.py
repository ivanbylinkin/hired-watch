"""Engagement nudges (application/send_engagement_nudges.py): the waitlist
"invited but never signed up" reminder, and the "signed up but stuck before
criteria/searches" onboarding reminder.
"""
import pytest

from jobwatch.application.send_engagement_nudges import SendEngagementNudges
from jobwatch.container import wiring
from jobwatch.infrastructure.sqlite import connection as db_connection
from jobwatch.infrastructure.sqlite import users as users_repo
from jobwatch.infrastructure.sqlite.poll_state import SqlitePollStateRepo
from jobwatch.infrastructure.sqlite.profiles import SqliteProfileRepo
from jobwatch.infrastructure.sqlite.users import SqliteUserRepo
from jobwatch.infrastructure.sqlite.waitlist import SqliteWaitlistRepo

OPS_TOKEN = "ops-secret"


@pytest.fixture()
def ops_token(monkeypatch):
    from jobwatch.presentation.http import poll_routes
    monkeypatch.setattr(poll_routes, "POLL_OPS_TOKEN", OPS_TOKEN)

_users = SqliteUserRepo()
_profiles = SqliteProfileRepo()
_waitlist = SqliteWaitlistRepo()
_poll_state = SqlitePollStateRepo()


class StubEmailSender:
    """Captures both nudge calls; can be told to fail (return False) or
    blow up (raise) for a specific address."""

    def __init__(self, ok: bool = True, raise_for: tuple = ()):
        self.waitlist_nudges = []
        self.onboarding_nudges = []
        self.ok = ok
        self.raise_for = set(raise_for)

    def send_waitlist_nudge(self, email, link):
        if email in self.raise_for:
            raise RuntimeError("smtp exploded")
        self.waitlist_nudges.append({"email": email, "link": link})
        return self.ok

    def send_announcement(self, email, display_name, subject, heading,
                          paragraphs, cta_label="", cta_url=""):
        if email in self.raise_for:
            raise RuntimeError("smtp exploded")
        self.onboarding_nudges.append({
            "email": email, "display_name": display_name, "subject": subject,
            "heading": heading, "paragraphs": paragraphs,
            "cta_label": cta_label, "cta_url": cta_url})
        return self.ok


def _make_nudges(sender, after_days: int = 3) -> SendEngagementNudges:
    return SendEngagementNudges(
        _users, _profiles, _waitlist, _poll_state, sender,
        "http://testserver", "http://testserver/settings", after_days)


def _age_waitlist(email: str, days_ago: int):
    with db_connection.conn() as c:
        c.execute(
            "UPDATE waitlist SET invited_at=datetime('now', ?) WHERE email=?",
            (f"-{days_ago} days", email))


def _age_user(user_id: str, days_ago: int):
    with db_connection.conn() as c:
        c.execute(
            "UPDATE users SET created_at=datetime('now', ?) WHERE id=?",
            (f"-{days_ago} days", user_id))


def _mk_user(uid: str, *, confirmed: bool = True, active: bool = True,
             criteria: str = "", searches: str = "[]",
             profile_active: bool = True, days_ago: int = 5) -> str:
    email = f"{uid}@example.com"
    _users.create_user(uid, email, "hash", uid.title(), f"jw-{uid}", f"{uid}.tok")
    if confirmed:
        _users.confirm_email(uid)
    if not active:
        _users.set_active(uid, False)
    with db_connection.conn() as c:
        c.execute(
            "UPDATE profiles SET criteria=?, searches_json=?, active=? "
            "WHERE user_id=?",
            (criteria, searches, int(profile_active), uid))
    _age_user(uid, days_ago)
    return email


# ---------------------------------------------------------------- waitlist

def test_waitlist_nudge_fires_after_threshold(fresh_db):
    _waitlist.add("late@example.com")
    _waitlist.mark_invited("late@example.com", "somehash")
    _age_waitlist("late@example.com", 5)
    sender = StubEmailSender()
    result = _make_nudges(sender).execute()
    assert result.waitlist_nudged == 1
    assert sender.waitlist_nudges[0]["email"] == "late@example.com"
    assert "/signup?invite_token=" in sender.waitlist_nudges[0]["link"]
    # the token was rotated: the old hash is gone
    entry = _waitlist.get("late@example.com")
    assert entry.invite_token_hash != "somehash"


def test_waitlist_nudge_skips_before_threshold(fresh_db):
    _waitlist.add("fresh@example.com")
    _waitlist.mark_invited("fresh@example.com", "somehash")
    _age_waitlist("fresh@example.com", 1)
    sender = StubEmailSender()
    assert _make_nudges(sender).execute().waitlist_nudged == 0
    assert sender.waitlist_nudges == []


def test_waitlist_nudge_skips_never_invited(fresh_db):
    _waitlist.add("uninvited@example.com")  # invited_at stays NULL
    sender = StubEmailSender()
    result = _make_nudges(sender).execute()
    assert result.waitlist_checked == 0
    assert sender.waitlist_nudges == []


def test_waitlist_nudge_skips_once_signed_up(fresh_db):
    _waitlist.add("signedup@example.com")
    _waitlist.mark_invited("signedup@example.com", "somehash")
    _age_waitlist("signedup@example.com", 5)
    _users.create_user("u1", "signedup@example.com", "hash", "U1", "jw-u1", "u1.tok")
    sender = StubEmailSender()
    assert _make_nudges(sender).execute().waitlist_nudged == 0
    assert sender.waitlist_nudges == []


def test_waitlist_nudge_sends_once(fresh_db):
    _waitlist.add("twice@example.com")
    _waitlist.mark_invited("twice@example.com", "somehash")
    _age_waitlist("twice@example.com", 5)
    sender = StubEmailSender()
    nudges = _make_nudges(sender)
    assert nudges.execute().waitlist_nudged == 1
    # re-invited timestamp resets each run (mark_invited rotates it), but the
    # marker still blocks a second send
    _age_waitlist("twice@example.com", 5)
    assert nudges.execute().waitlist_nudged == 0
    assert len(sender.waitlist_nudges) == 1


def test_waitlist_nudge_failed_send_not_marked(fresh_db):
    _waitlist.add("bounced@example.com")
    _waitlist.mark_invited("bounced@example.com", "somehash")
    _age_waitlist("bounced@example.com", 5)
    sender = StubEmailSender(ok=False)
    nudges = _make_nudges(sender)
    assert nudges.execute().waitlist_nudged == 0
    assert _poll_state.get_kv("waitlist_nudge:bounced@example.com") is None


# -------------------------------------------------------------- onboarding

def test_onboarding_nudge_no_criteria(fresh_db):
    _mk_user("u1", criteria="", searches='[{"search_term":"x"}]')
    sender = StubEmailSender()
    result = _make_nudges(sender).execute()
    assert result.onboarding_nudged == 1
    n = sender.onboarding_nudges[0]
    assert n["email"] == "u1@example.com"
    assert n["cta_url"] == "http://testserver/settings"
    assert "fit criteria" in n["paragraphs"][0]


def test_onboarding_nudge_no_searches(fresh_db):
    _mk_user("u1", criteria="x", searches="[]")
    sender = StubEmailSender()
    result = _make_nudges(sender).execute()
    assert result.onboarding_nudged == 1
    assert "search" in sender.onboarding_nudges[0]["paragraphs"][0]


def test_onboarding_nudge_polling_off(fresh_db):
    _mk_user("u1", criteria="x", searches='[{"search_term":"x"}]',
             profile_active=False)
    sender = StubEmailSender()
    result = _make_nudges(sender).execute()
    assert result.onboarding_nudged == 1
    assert "switched off" in sender.onboarding_nudges[0]["paragraphs"][0]


def test_onboarding_nudge_skips_fully_set_up(fresh_db):
    _mk_user("u1", criteria="x", searches='[{"search_term":"x"}]')
    sender = StubEmailSender()
    assert _make_nudges(sender).execute().onboarding_nudged == 0
    assert sender.onboarding_nudges == []


def test_onboarding_nudge_skips_unconfirmed(fresh_db):
    _mk_user("u1", confirmed=False, criteria="", searches="[]")
    sender = StubEmailSender()
    result = _make_nudges(sender).execute()
    assert result.onboarding_checked == 0
    assert sender.onboarding_nudges == []


def test_onboarding_nudge_skips_disabled_account(fresh_db):
    _mk_user("u1", active=False, criteria="", searches="[]")
    sender = StubEmailSender()
    result = _make_nudges(sender).execute()
    assert result.onboarding_checked == 0
    assert sender.onboarding_nudges == []


def test_onboarding_nudge_skips_before_threshold(fresh_db):
    _mk_user("u1", criteria="", searches="[]", days_ago=1)
    sender = StubEmailSender()
    assert _make_nudges(sender).execute().onboarding_nudged == 0


def test_onboarding_nudge_sends_once(fresh_db):
    _mk_user("u1", criteria="", searches="[]")
    sender = StubEmailSender()
    nudges = _make_nudges(sender)
    assert nudges.execute().onboarding_nudged == 1
    assert nudges.execute().onboarding_nudged == 0
    assert len(sender.onboarding_nudges) == 1


def test_onboarding_nudge_failed_send_not_marked(fresh_db):
    _mk_user("u1", criteria="", searches="[]")
    sender = StubEmailSender(ok=False)
    assert _make_nudges(sender).execute().onboarding_nudged == 0
    assert _poll_state.get_kv("onboarding_nudge:u1") is None


# ------------------------------------------------------------- isolation

def test_one_item_failure_does_not_stop_others(fresh_db):
    _waitlist.add("boom@example.com")
    _waitlist.mark_invited("boom@example.com", "somehash")
    _age_waitlist("boom@example.com", 5)
    _waitlist.add("fine@example.com")
    _waitlist.mark_invited("fine@example.com", "somehash")
    _age_waitlist("fine@example.com", 5)
    _mk_user("u1", criteria="", searches="[]")
    sender = StubEmailSender(raise_for=("boom@example.com",))
    result = _make_nudges(sender).execute()
    assert result.waitlist_nudged == 1  # fine@ still went out
    assert result.onboarding_nudged == 1
    assert sender.waitlist_nudges[0]["email"] == "fine@example.com"


# ---------------------------------------------------------------- ops route

def test_ops_engagement_nudges_requires_bearer(client, ops_token):
    resp = client.post("/ops/engagement-nudges")
    assert resp.status_code == 401
    resp = client.post("/ops/engagement-nudges",
                       headers={"Authorization": "Bearer wrong"})
    assert resp.status_code == 401


def test_ops_engagement_nudges_starts_sweep(client, ops_token):
    resp = client.post("/ops/engagement-nudges",
                       headers={"Authorization": f"Bearer {OPS_TOKEN}"})
    assert resp.status_code == 200
    assert resp.text == "engagement nudges started"


# ------------------------------------------------------- admin panel: preview

def test_admin_previews_onboarding_nudge_for_stalled_user(auth_client):
    """A stalled account (here: has searches but no criteria) previews
    immediately, with no need to wait out ENGAGEMENT_NUDGE_AFTER_DAYS — a
    preview is read-only and shows what WOULD send, not what's due right now."""
    client, admin, _pw = auth_client
    users_repo.set_admin(admin["id"], True)
    with db_connection.conn() as c:
        c.execute(
            "UPDATE profiles SET criteria=?, searches_json=? WHERE user_id=?",
            ("", '[{"search_term":"x"}]', admin["id"]))
    resp = client.get(f"/admin/users/{admin['id']}/nudge-preview")
    assert resp.status_code == 200
    assert "fit criteria" in resp.text


def test_admin_preview_404s_for_fully_set_up_user(auth_client):
    client, admin, _pw = auth_client
    users_repo.set_admin(admin["id"], True)
    with db_connection.conn() as c:
        c.execute(
            "UPDATE profiles SET criteria=?, searches_json=? WHERE user_id=?",
            ("x", '[{"search_term":"x"}]', admin["id"]))
    resp = client.get(f"/admin/users/{admin['id']}/nudge-preview")
    assert resp.status_code == 404


def test_admin_previews_waitlist_nudge(auth_client):
    client, admin, _pw = auth_client
    users_repo.set_admin(admin["id"], True)
    wiring.waitlist.add("previewme@example.com")
    wiring.waitlist.mark_invited("previewme@example.com", "somehash")
    resp = client.get("/admin/waitlist/nudge-preview?email=previewme@example.com")
    assert resp.status_code == 200
    assert "still waiting" in resp.text
    # never mutates the real invite — preview uses a placeholder token
    assert wiring.waitlist.get("previewme@example.com").invite_token_hash == "somehash"


def test_admin_preview_404s_for_uninvited_waitlist_entry(auth_client):
    client, admin, _pw = auth_client
    users_repo.set_admin(admin["id"], True)
    wiring.waitlist.add("notinvited@example.com")
    resp = client.get("/admin/waitlist/nudge-preview?email=notinvited@example.com")
    assert resp.status_code == 404


def test_admin_preview_requires_admin(auth_client):
    client, _user, _pw = auth_client  # not promoted to admin
    resp = client.get(f"/admin/users/{_user['id']}/nudge-preview")
    assert resp.status_code == 404


# -------------------------------------------------------- admin panel: mute

def test_admin_mutes_and_unmutes_onboarding_nudge(auth_client):
    client, admin, _pw = auth_client
    users_repo.set_admin(admin["id"], True)
    resp = client.post(f"/admin/users/{admin['id']}/nudge-mute")
    assert resp.status_code in (200, 303)
    assert (_poll_state.get_kv(f"onboarding_nudge_optout:{admin['id']}") or {}).get("on") is True

    resp = client.post(f"/admin/users/{admin['id']}/nudge-unmute")
    assert resp.status_code in (200, 303)
    assert (_poll_state.get_kv(f"onboarding_nudge_optout:{admin['id']}") or {}).get("on") is False


def test_muted_user_is_not_nudged(fresh_db):
    _mk_user("u1", criteria="", searches="[]")
    _poll_state.set_kv("onboarding_nudge_optout:u1", {"on": True})
    sender = StubEmailSender()
    result = _make_nudges(sender).execute()
    assert result.onboarding_nudged == 0
    assert sender.onboarding_nudges == []


def test_admin_mutes_and_unmutes_waitlist_nudge(auth_client):
    client, admin, _pw = auth_client
    users_repo.set_admin(admin["id"], True)
    wiring.waitlist.add("mutee@example.com")
    resp = client.post("/admin/waitlist/nudge-mute", data={"email": "mutee@example.com"})
    assert resp.status_code in (200, 303)
    assert (_poll_state.get_kv("waitlist_nudge_optout:mutee@example.com") or {}).get("on") is True

    resp = client.post("/admin/waitlist/nudge-unmute", data={"email": "mutee@example.com"})
    assert resp.status_code in (200, 303)
    assert (_poll_state.get_kv("waitlist_nudge_optout:mutee@example.com") or {}).get("on") is False


def test_muted_waitlist_entry_is_not_nudged(fresh_db):
    _waitlist.add("muted@example.com")
    _waitlist.mark_invited("muted@example.com", "somehash")
    _age_waitlist("muted@example.com", 5)
    _poll_state.set_kv("waitlist_nudge_optout:muted@example.com", {"on": True})
    sender = StubEmailSender()
    result = _make_nudges(sender).execute()
    assert result.waitlist_nudged == 0
    assert sender.waitlist_nudges == []


# --------------------------------------------- admin panel: Onboarding column

# ------------------------------------------------- admin panel: manual trigger

def test_admin_page_shows_auto_send_off_by_default(auth_client):
    """config.ENGAGEMENT_NUDGE_HOUR_UTC defaults to -1 (manual-only during
    beta) — both panels must say so, not silently imply a cron is running."""
    client, admin, _pw = auth_client
    users_repo.set_admin(admin["id"], True)
    resp = client.get("/admin")
    assert resp.status_code == 200
    assert resp.text.count("manual only") == 2  # onboarding panel + waitlist panel
    assert "Onboarding nudges" in resp.text
    assert "Waitlist nudges" in resp.text
    assert 'action="/admin/nudges/run-onboarding"' in resp.text
    assert 'action="/admin/nudges/run-waitlist"' in resp.text


def test_admin_page_shows_auto_send_on_when_hour_set(auth_client, monkeypatch):
    from jobwatch.presentation.http import admin_routes
    monkeypatch.setattr(admin_routes.config, "ENGAGEMENT_NUDGE_HOUR_UTC", 15)
    client, admin, _pw = auth_client
    users_repo.set_admin(admin["id"], True)
    resp = client.get("/admin")
    assert resp.text.count("daily at 15:00 UTC") == 2


def test_admin_manual_nudge_triggers_require_admin(auth_client):
    client, _user, _pw = auth_client  # not promoted to admin
    assert client.post("/admin/nudges/run-onboarding").status_code == 404
    assert client.post("/admin/nudges/run-waitlist").status_code == 404


def test_admin_manual_nudge_triggers_start_each_sweep(auth_client):
    client, admin, _pw = auth_client
    users_repo.set_admin(admin["id"], True)
    assert client.post("/admin/nudges/run-onboarding").status_code in (200, 303)
    assert client.post("/admin/nudges/run-waitlist").status_code in (200, 303)


# --------------------------------------------------- admin panel: per-item Send

def test_admin_sends_onboarding_nudge_to_one_user_now(auth_client, monkeypatch):
    """Force-send bypasses the after-days wait — no need to age the account."""
    from jobwatch.infrastructure import resend_email
    monkeypatch.setattr(resend_email, "send_announcement", lambda *a, **k: True)
    client, admin, _pw = auth_client
    users_repo.set_admin(admin["id"], True)
    with db_connection.conn() as c:
        c.execute(
            "UPDATE profiles SET criteria=?, searches_json=? WHERE user_id=?",
            ("", '[{"search_term":"x"}]', admin["id"]))
    resp = client.post(f"/admin/users/{admin['id']}/nudge-send")
    assert resp.status_code in (200, 303)
    marker = _poll_state.get_kv(f"onboarding_nudge:{admin['id']}")
    assert marker is not None and marker["reason"] == "no criteria"


def test_admin_send_onboarding_nudge_rejects_fully_set_up_user(auth_client):
    client, admin, _pw = auth_client
    users_repo.set_admin(admin["id"], True)
    with db_connection.conn() as c:
        c.execute(
            "UPDATE profiles SET criteria=?, searches_json=? WHERE user_id=?",
            ("x", '[{"search_term":"x"}]', admin["id"]))
    resp = client.post(f"/admin/users/{admin['id']}/nudge-send", follow_redirects=False)
    assert resp.status_code == 303
    assert "kind=error" in resp.headers["location"]
    assert _poll_state.get_kv(f"onboarding_nudge:{admin['id']}") is None


def test_admin_sends_waitlist_nudge_to_one_address_now(auth_client, monkeypatch):
    """Force-send bypasses the after-days wait — freshly invited is fine."""
    from jobwatch.infrastructure import resend_email
    monkeypatch.setattr(resend_email, "send_waitlist_nudge", lambda *a, **k: True)
    client, admin, _pw = auth_client
    users_repo.set_admin(admin["id"], True)
    wiring.waitlist.add("sendnow@example.com")
    wiring.waitlist.mark_invited("sendnow@example.com", "somehash")
    resp = client.post("/admin/waitlist/nudge-send", data={"email": "sendnow@example.com"})
    assert resp.status_code in (200, 303)
    assert _poll_state.get_kv("waitlist_nudge:sendnow@example.com") is not None
    # a fresh token was rotated
    assert wiring.waitlist.get("sendnow@example.com").invite_token_hash != "somehash"


def test_admin_send_waitlist_nudge_rejects_uninvited(auth_client):
    client, admin, _pw = auth_client
    users_repo.set_admin(admin["id"], True)
    wiring.waitlist.add("notinvited2@example.com")
    resp = client.post("/admin/waitlist/nudge-send",
                       data={"email": "notinvited2@example.com"},
                       follow_redirects=False)
    assert resp.status_code == 303
    assert "kind=error" in resp.headers["location"]


def test_admin_page_shows_onboarding_step(auth_client):
    # A fresh signup has no searches yet — that's the stall a brand-new
    # account shows in the admin table before it shows "needs criteria".
    client, admin, _pw = auth_client
    users_repo.set_admin(admin["id"], True)
    resp = client.get("/admin")
    assert resp.status_code == 200
    assert "needs searches" in resp.text
    assert "Onboarding" in resp.text
