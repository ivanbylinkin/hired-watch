"""SIGNUP_MODE=open: public self-serve signup + its abuse defenses (Phase B).

Mirrors test_gating.py's billing_on / test_waitlist.py's cap_one pattern:
monkeypatch container.config, then rebuild the wired use case(s) against the
same live repos so a route's `wiring.sign_up.execute(...)` reflects the
change. SIGNUP_MODE=invite (the conftest default) is exercised by the
existing test_smoke_auth.py/test_waitlist.py/test_gating.py suites — this
file only adds the open-mode behavior and its layered abuse defenses
(disposable-email blocklist, durable per-IP/per-address daily caps,
Turnstile), plus a handful of invite-mode regression checks confirming those
same defenses stay off in the default mode.
"""
import pytest

from jobwatch import application
from jobwatch.container import config, wiring
from jobwatch.infrastructure.email_policy import DisposableEmailPolicy
from jobwatch.infrastructure.sqlite import users as users_repo
from jobwatch.presentation.http import _shared

from .conftest import INVITE_CODE

DISPOSABLE_DOMAIN_EMAIL = "nope@mailinator.com"


@pytest.fixture()
def open_mode(monkeypatch):
    """SIGNUP_MODE=open, with the real disposable-email policy wired in —
    rebuilds wiring.sign_up/join_waitlist the same way test_waitlist.cap_one
    rebuilds wiring.sign_up for a monkeypatched BETA_USER_CAP."""
    monkeypatch.setattr(config, "SIGNUP_MODE", "open")
    policy = DisposableEmailPolicy()
    open_sign_up = application.SignUp(
        wiring.users, wiring._email_tokens, wiring._email_sender,
        config.WEBHOOK_TOKEN, wiring.waitlist, beta_cap=0,
        signup_mode="open", email_policy=policy)
    monkeypatch.setattr(wiring, "sign_up", open_sign_up)
    open_join_waitlist = application.JoinWaitlist(wiring.waitlist, policy)
    monkeypatch.setattr(wiring, "join_waitlist", open_join_waitlist)
    return policy


def _signup(client, email, tos_accepted=True, **extra):
    data = {
        "display_name": "Open Signup",
        "email": email,
        "password": "supersecretpassword",
    }
    if tos_accepted:
        data["tos_accepted"] = "true"
    data.update(extra)
    return client.post("/signup", data=data)


# --------------------------------------------------------------- open mode

def test_open_signup_page_hides_invite_field_shows_tos(client, open_mode):
    resp = client.get("/signup")
    assert resp.status_code == 200
    assert 'name="invite"' not in resp.text
    assert 'name="tos_accepted"' in resp.text


def test_open_signup_without_invite_code_succeeds(client, open_mode, sent_emails):
    resp = _signup(client, "opensignup@example.com")
    assert resp.status_code == 200, resp.text
    user = users_repo.get_user_by_email("opensignup@example.com")
    assert user is not None
    assert len(sent_emails["confirm"]) == 1


def test_open_signup_records_tos_acceptance(client, open_mode, sent_emails):
    _signup(client, "tosaccepted@example.com")
    user = users_repo.get_user_by_email("tosaccepted@example.com")
    assert user["tos_accepted_at"] is not None


def test_open_signup_without_tos_is_rejected(client, open_mode, sent_emails):
    resp = _signup(client, "notos@example.com", tos_accepted=False)
    assert resp.status_code == 400
    assert users_repo.get_user_by_email("notos@example.com") is None
    assert not sent_emails["confirm"]


def test_open_signup_disposable_domain_rejected(client, open_mode, sent_emails):
    resp = _signup(client, DISPOSABLE_DOMAIN_EMAIL)
    assert resp.status_code == 400
    assert "permanent email address" in resp.text.lower()
    assert users_repo.get_user_by_email(DISPOSABLE_DOMAIN_EMAIL) is None
    assert not sent_emails["confirm"]


def test_open_join_waitlist_disposable_domain_rejected(client, open_mode):
    resp = client.post("/waitlist", data={"email": DISPOSABLE_DOMAIN_EMAIL})
    assert resp.status_code == 400
    assert wiring.waitlist.get(DISPOSABLE_DOMAIN_EMAIL) is None


def test_open_signup_ip_daily_cap(client, open_mode, sent_emails, monkeypatch):
    monkeypatch.setattr(config, "SIGNUPS_PER_IP_PER_DAY", 3)
    for i in range(3):
        resp = _signup(client, f"ipcap{i}@example.com")
        assert resp.status_code == 200, resp.text
    resp = _signup(client, "ipcap-overflow@example.com")
    assert resp.status_code == 429
    assert users_repo.get_user_by_email("ipcap-overflow@example.com") is None


# ----------------------------------------------------------- invite mode

def test_invite_mode_still_requires_invite_code(client, sent_emails):
    """Default SIGNUP_MODE=invite (conftest doesn't set it): omitting the
    invite code still fails, exactly like before this feature existed."""
    resp = client.post("/signup", data={
        "display_name": "Old Way", "email": "stillinvite@example.com",
        "password": "supersecretpassword"})
    assert resp.status_code == 400
    assert "Invalid invite code" in resp.text
    assert users_repo.get_user_by_email("stillinvite@example.com") is None


def test_invite_mode_disposable_domain_allowed(client, sent_emails):
    """email_policy defaults to None on the conftest-built wiring.sign_up
    (invite mode) -> no disposable-domain check at all."""
    resp = client.post("/signup", data={
        "display_name": "Household", "email": DISPOSABLE_DOMAIN_EMAIL,
        "password": "supersecretpassword", "invite": INVITE_CODE})
    assert resp.status_code == 200, resp.text
    assert users_repo.get_user_by_email(DISPOSABLE_DOMAIN_EMAIL) is not None


def test_invite_mode_signup_page_has_no_tos_checkbox(client):
    resp = client.get("/signup")
    assert resp.status_code == 200
    assert 'name="tos_accepted"' not in resp.text
    assert 'name="invite"' in resp.text


# -------------------------------------------------- email-address daily cap
# (active in BOTH signup modes — conftest default "invite" is fine here)

def test_resend_confirmation_email_address_daily_cap_is_no_leak(
        client, sent_emails, monkeypatch):
    monkeypatch.setattr(config, "EMAILS_PER_ADDRESS_PER_DAY", 1)
    client.post("/signup", data={
        "display_name": "Capped", "email": "emailcap@example.com",
        "password": "supersecretpassword", "invite": INVITE_CODE})
    assert len(sent_emails["confirm"]) == 1

    # first resend spends the address's daily cap (limit=1 already used by
    # the initial signup email would be a different bucket than "email_addr"
    # is keyed on the resend/forgot routes only, so this first resend is the
    # one that spends it)
    resp1 = client.post("/resend-confirmation", data={"email": "emailcap@example.com"})
    assert resp1.status_code == 200
    assert len(sent_emails["confirm"]) == 2

    # second resend: cap already spent -> same 200 check-email page, no email sent
    resp2 = client.post("/resend-confirmation", data={"email": "emailcap@example.com"})
    assert resp2.status_code == 200
    assert resp2.text == resp1.text
    assert len(sent_emails["confirm"]) == 2


def test_forgot_email_address_daily_cap_is_no_leak(client, sent_emails, monkeypatch):
    monkeypatch.setattr(config, "EMAILS_PER_ADDRESS_PER_DAY", 1)
    client.post("/signup", data={
        "display_name": "Forgetful", "email": "forgotcap@example.com",
        "password": "supersecretpassword", "invite": INVITE_CODE})

    resp1 = client.post("/forgot", data={"email": "forgotcap@example.com"})
    assert resp1.status_code == 200
    assert len(sent_emails["reset"]) == 1

    resp2 = client.post("/forgot", data={"email": "forgotcap@example.com"})
    assert resp2.status_code == 200
    assert resp2.text == resp1.text
    assert len(sent_emails["reset"]) == 1


# ------------------------------------------------------------------ turnstile

@pytest.fixture()
def turnstile_keys(monkeypatch):
    monkeypatch.setattr(config, "TURNSTILE_SITE_KEY", "site-key-test")
    monkeypatch.setattr(config, "TURNSTILE_SECRET_KEY", "secret-key-test")


def test_turnstile_widget_hidden_when_unconfigured(client):
    resp = client.get("/signup")
    assert "cf-turnstile" not in resp.text
    assert "challenges.cloudflare.com" not in resp.text


def test_turnstile_widget_shown_when_configured(client, turnstile_keys):
    resp = client.get("/signup")
    assert "cf-turnstile" in resp.text
    assert "challenges.cloudflare.com" in resp.text


def test_turnstile_verify_failure_rejects_signup(
        client, sent_emails, turnstile_keys, monkeypatch):
    class FakeResp:
        def json(self):
            return {"success": False}

    monkeypatch.setattr(_shared.requests, "post", lambda *a, **k: FakeResp())
    resp = client.post("/signup", data={
        "display_name": "Bot", "email": "bot@example.com",
        "password": "supersecretpassword", "invite": INVITE_CODE,
        "cf-turnstile-response": "whatever"})
    assert resp.status_code == 400
    assert users_repo.get_user_by_email("bot@example.com") is None
    assert not sent_emails["confirm"]


def test_turnstile_network_error_fails_open(
        client, sent_emails, turnstile_keys, monkeypatch):
    def boom(*a, **k):
        raise ConnectionError("network is down")

    monkeypatch.setattr(_shared.requests, "post", boom)
    resp = client.post("/signup", data={
        "display_name": "Real Human", "email": "human@example.com",
        "password": "supersecretpassword", "invite": INVITE_CODE,
        "cf-turnstile-response": "whatever"})
    assert resp.status_code == 200, resp.text
    assert users_repo.get_user_by_email("human@example.com") is not None
