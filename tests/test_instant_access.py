"""Instant Access Mode: admin toggle + the SignUp bypass it grants.

While on with slots remaining, a waitlist/beta-cap-gated signup with no
invite token gets signed straight in on an unconfirmed account instead of
being sent to the waitlist page — see application.sign_up.SignUp's
instant-access branch and wiring._instant_access_try_consume.
"""
import pytest

from jobwatch import application
from jobwatch.container import config, wiring
from jobwatch.infrastructure.email_policy import DisposableEmailPolicy
from jobwatch.infrastructure.sqlite import users as users_repo


@pytest.fixture()
def waitlist_mode_instant(monkeypatch):
    """SIGNUP_MODE=waitlist, with the real Instant Access gate wired in (the
    same wiring._instant_access_try_consume the production wiring.sign_up
    uses) — same rebuild pattern as test_waitlist.py's waitlist_mode fixture,
    plus sessions/instant_access_gate so this instance can actually grant
    instant access."""
    monkeypatch.setattr(config, "SIGNUP_MODE", "waitlist")
    policy = DisposableEmailPolicy()
    sign_up = application.SignUp(
        wiring.users, wiring._email_tokens, wiring._email_sender,
        config.WEBHOOK_TOKEN, wiring.waitlist, beta_cap=0,
        signup_mode="waitlist", email_policy=policy,
        sessions=wiring._sessions, session_ttl_days=config.SESSION_TTL_DAYS,
        instant_access_gate=wiring._instant_access_try_consume)
    monkeypatch.setattr(wiring, "sign_up", sign_up)
    monkeypatch.setattr(
        wiring, "join_waitlist", application.JoinWaitlist(wiring.waitlist, policy))
    return policy


def _signup(client, email, **extra):
    data = {"display_name": "Instant User", "email": email,
            "password": "supersecretpassword", "tos_accepted": "true"}
    data.update(extra)
    return client.post("/signup", data=data, follow_redirects=False)


# ------------------------------------------------------------- admin toggle

def test_admin_instant_access_toggle_on_writes_kv(auth_client):
    client, admin, _pw = auth_client
    users_repo.set_admin(admin["id"], True)
    resp = client.post("/admin/instant-access", data={"active": "1", "slots": "3"},
                       follow_redirects=False)
    assert resp.status_code == 303
    kv = wiring.poll_state.get_kv("instant_access_mode")
    assert kv == {"active": True, "remaining": 3}


def test_admin_instant_access_toggle_off_keeps_remaining(auth_client):
    client, admin, _pw = auth_client
    users_repo.set_admin(admin["id"], True)
    wiring.poll_state.set_kv("instant_access_mode", {"active": True, "remaining": 5})
    client.post("/admin/instant-access", data={"active": "0", "slots": ""})
    kv = wiring.poll_state.get_kv("instant_access_mode")
    assert kv == {"active": False, "remaining": 5}
    # re-enabling with no slots given resumes at the same remaining count
    client.post("/admin/instant-access", data={"active": "1", "slots": ""})
    assert wiring.poll_state.get_kv("instant_access_mode") == \
        {"active": True, "remaining": 5}


# --------------------------------------------------------------- GET /signup

def test_signup_page_shows_form_when_instant_access_open(client, waitlist_mode_instant):
    wiring.poll_state.set_kv("instant_access_mode", {"active": True, "remaining": 1})
    resp = client.get("/signup")
    assert resp.status_code == 200
    assert 'action="/signup"' in resp.text
    assert "Join the waitlist" not in resp.text


def test_signup_page_shows_waitlist_when_instant_access_closed(client, waitlist_mode_instant):
    wiring.poll_state.set_kv("instant_access_mode", {"active": False, "remaining": 0})
    resp = client.get("/signup")
    assert resp.status_code == 200
    assert "Join the waitlist" in resp.text


# ---------------------------------------------------------------- signup flow

def test_instant_access_signup_signs_in_and_decrements(client, waitlist_mode_instant,
                                                        sent_emails):
    wiring.poll_state.set_kv("instant_access_mode", {"active": True, "remaining": 1})
    resp = _signup(client, "instant@example.com")
    assert resp.status_code == 303
    assert resp.headers["location"] == "/"
    assert "jw_session" in resp.cookies

    user = users_repo.get_user_by_email("instant@example.com")
    assert user is not None
    assert user["email_confirmed_at"] is None
    assert sent_emails["confirm"][-1][0] == "instant@example.com"

    # waitlist untouched — this signup never went through it
    assert wiring.waitlist.get("instant@example.com") is None

    # slot consumed and mode auto-deactivated at 0 remaining
    assert wiring.poll_state.get_kv("instant_access_mode") == \
        {"active": False, "remaining": 0}

    # the session actually works and the dashboard shows the unverified banner
    dash = client.get("/")
    assert dash.status_code == 200
    assert "Confirm your email" in dash.text
    assert "instant@example.com" in dash.text


def test_instant_access_exhausted_falls_back_to_waitlist(client, waitlist_mode_instant,
                                                          sent_emails):
    wiring.poll_state.set_kv("instant_access_mode", {"active": True, "remaining": 1})
    _signup(client, "first@example.com")
    client.cookies.clear()

    resp = _signup(client, "second@example.com")
    assert resp.status_code == 400
    assert users_repo.get_user_by_email("second@example.com") is None


def test_instant_access_ignored_when_valid_token_present(client, waitlist_mode_instant,
                                                          sent_emails, monkeypatch):
    """A real invite token still wins over instant access — no slot burned."""
    from jobwatch.infrastructure import resend_email
    sent = []
    monkeypatch.setattr(resend_email, "send_waitlist_invite",
                        lambda email, link: sent.append((email, link)) or True)
    wiring.poll_state.set_kv("instant_access_mode", {"active": True, "remaining": 1})
    client.post("/waitlist", data={"email": "invited@example.com"})
    wiring.invite_from_waitlist.execute(
        application.InviteFromWaitlistCommand(email="invited@example.com"))
    raw_token = sent[0][1].split("invite_token=", 1)[1]
    resp = _signup(client, "invited@example.com", invite_token=raw_token)
    assert resp.status_code == 200
    # ordinary confirm-later flow (no session cookie set), slot untouched
    assert "jw_session" not in resp.cookies
    assert wiring.poll_state.get_kv("instant_access_mode") == \
        {"active": True, "remaining": 1}


# ------------------------------------------------------- authenticated resend

def test_account_resend_confirmation_requires_login(client):
    resp = client.post("/api/account/resend-confirmation")
    assert resp.status_code in (401, 303)


def test_account_resend_confirmation_sends_to_own_address(client, waitlist_mode_instant,
                                                           sent_emails):
    wiring.poll_state.set_kv("instant_access_mode", {"active": True, "remaining": 1})
    _signup(client, "resend-me@example.com")
    before = len(sent_emails["confirm"])
    resp = client.post("/api/account/resend-confirmation")
    assert resp.status_code == 200
    assert len(sent_emails["confirm"]) == before + 1
    assert sent_emails["confirm"][-1][0] == "resend-me@example.com"
