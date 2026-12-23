"""Beta user cap + waitlist + invite redemption (Phase A item 3).

BETA_USER_CAP=0 (conftest default — the env var is unset) keeps every other
test green with today's behavior; these tests flip the cap on per-test via
the `cap_one` fixture, which monkeypatches config.BETA_USER_CAP (read live
by _shared.beta_waitlist_active) and rebuilds wiring.sign_up with the cap
(SignUp captures beta_cap at construction).
"""
import pytest

from jobwatch import application
from jobwatch.container import config, wiring
from jobwatch.infrastructure import resend_email
from jobwatch.infrastructure.email_policy import DisposableEmailPolicy
from jobwatch.infrastructure.sqlite import users as users_repo

from .conftest import INVITE_CODE

OPS_TOKEN = "ops-secret"


@pytest.fixture()
def cap_one(monkeypatch):
    """Beta cap = 1: with one existing account (auth_client), the beta is
    full. Rebuilds wiring.sign_up against the same live repos with the cap
    active; routes read wiring.sign_up at call time, so the swap sticks."""
    monkeypatch.setattr(config, "BETA_USER_CAP", 1)
    capped_sign_up = application.SignUp(
        wiring.users, wiring._email_tokens, wiring._email_sender,
        config.WEBHOOK_TOKEN, wiring.waitlist, beta_cap=1)
    monkeypatch.setattr(wiring, "sign_up", capped_sign_up)


@pytest.fixture()
def ops_token(monkeypatch):
    from jobwatch.presentation.http import poll_routes
    monkeypatch.setattr(poll_routes, "POLL_OPS_TOKEN", OPS_TOKEN)


@pytest.fixture()
def invite_emails(monkeypatch):
    """Capture waitlist-invite links instead of calling Resend."""
    sent = []

    def fake_invite(email, link):
        sent.append((email, link))
        return True

    monkeypatch.setattr(resend_email, "send_waitlist_invite", fake_invite)
    return sent


def _signup(client, email, invite_token=""):
    data = {"display_name": "Wait Lister", "email": email,
            "password": "supersecretpassword", "invite": INVITE_CODE}
    if invite_token:
        data["invite_token"] = invite_token
    return client.post("/signup", data=data)


# --------------------------------------------------------------- cap off

def test_cap_off_signup_unchanged(client, sent_emails):
    """Default BETA_USER_CAP=0: normal signup, no waitlist anywhere."""
    resp = client.get("/signup")
    assert resp.status_code == 200
    assert "Join the waitlist" not in resp.text
    resp = _signup(client, "capoff@example.com")
    assert resp.status_code == 200
    assert users_repo.get_user_by_email("capoff@example.com") is not None
    assert len(sent_emails["confirm"]) == 1


def test_cap_off_landing_shows_create_account(client):
    resp = client.get("/")
    assert "Create account" in resp.text
    assert "Join waitlist" not in resp.text


# ---------------------------------------------------------------- cap full

def test_full_beta_signup_page_shows_waitlist(auth_client, cap_one):
    client, _, _ = auth_client
    client.cookies.clear()
    resp = client.get("/signup")
    assert resp.status_code == 200
    assert "Join the waitlist" in resp.text
    assert 'action="/waitlist"' in resp.text


def test_full_beta_signup_page_with_token_shows_form(auth_client, cap_one):
    client, _, _ = auth_client
    client.cookies.clear()
    resp = client.get("/signup?invite_token=some-raw-token")
    assert resp.status_code == 200
    assert 'action="/signup"' in resp.text
    assert 'name="invite_token" value="some-raw-token"' in resp.text
    assert 'name="invite"' in resp.text  # invite code field unchanged


def test_full_beta_landing_cta_switches_to_waitlist(auth_client, cap_one):
    client, _, _ = auth_client
    client.cookies.clear()
    resp = client.get("/")
    assert "Join waitlist" in resp.text


def test_full_beta_signup_without_token_is_beta_full(auth_client, cap_one,
                                                     sent_emails):
    client, _, _ = auth_client
    client.cookies.clear()
    resp = _signup(client, "late@example.com")
    assert resp.status_code == 403
    assert "beta is currently full" in resp.text
    assert 'action="/waitlist"' in resp.text
    assert users_repo.get_user_by_email("late@example.com") is None
    assert not sent_emails["confirm"][1:]  # only auth_client's own


def test_full_beta_bogus_token_is_beta_full(auth_client, cap_one):
    client, _, _ = auth_client
    client.cookies.clear()
    resp = _signup(client, "late@example.com", invite_token="not-a-real-token")
    assert resp.status_code == 403
    assert users_repo.get_user_by_email("late@example.com") is None


# --------------------------------------------------------- energized waitlist

def test_waitlist_page_has_energized_copy_no_timer_by_default(auth_client, cap_one):
    """No wave set -> evergreen momentum copy, the new CTA, perks, and no
    countdown widget (the widget keys on data-deadline, not the bundled CSS)."""
    client, _, _ = auth_client
    client.cookies.clear()
    wiring.poll_state.set_kv("waitlist_wave", {})  # ensure cleared
    resp = client.get("/signup")
    assert "Claim my spot" in resp.text
    assert "invites go out every week" in resp.text
    assert "data-deadline" not in resp.text


def test_waitlist_page_shows_countdown_when_wave_set(auth_client, cap_one):
    client, _, _ = auth_client
    client.cookies.clear()
    wiring.poll_state.set_kv("waitlist_wave", {
        "next_wave_at": "2026-08-01T09:00:00Z", "spots": 12, "note": ""})
    resp = client.get("/signup")
    assert 'data-deadline="2026-08-01T09:00:00Z"' in resp.text
    assert "~12 invites" in resp.text


def test_full_beta_landing_shows_countdown_when_wave_set(auth_client, cap_one):
    client, _, _ = auth_client
    client.cookies.clear()
    wiring.poll_state.set_kv("waitlist_wave", {
        "next_wave_at": "2026-08-01T09:00:00Z", "spots": None, "note": ""})
    resp = client.get("/")
    assert "Next invite wave" in resp.text
    assert 'data-deadline="2026-08-01T09:00:00Z"' in resp.text


# ---------------------------------------------------------------- waitlist

def test_waitlist_join_and_idempotent_rejoin(client):
    resp = client.post("/waitlist", data={"email": "Hopeful@Example.com"})
    assert resp.status_code == 200
    assert "on the list" in resp.text
    entry = wiring.waitlist.get("hopeful@example.com")
    assert entry is not None

    # double-join: same response, still one row, no membership leak
    resp2 = client.post("/waitlist", data={"email": "hopeful@example.com"})
    assert resp2.status_code == 200
    assert "on the list" in resp2.text
    assert len([e for e in wiring.waitlist.list_all()
                if e.email == "hopeful@example.com"]) == 1


def test_waitlist_bad_email_rejected(client):
    resp = client.post("/waitlist", data={"email": "not-an-email"})
    assert resp.status_code == 400
    assert wiring.waitlist.list_all() == []


# ---------------------------------------------------------------- ops invite

def test_ops_invite_sends_link_with_token(client, ops_token, invite_emails):
    client.post("/waitlist", data={"email": "invitee@example.com"})
    resp = client.post("/ops/waitlist/invite",
                       json={"email": "invitee@example.com"},
                       headers={"Authorization": f"Bearer {OPS_TOKEN}"})
    assert resp.status_code == 200
    assert resp.json() == {"ok": True, "email": "invitee@example.com"}
    entry = wiring.waitlist.get("invitee@example.com")
    assert entry.invited_at is not None
    assert entry.invite_token_hash
    assert len(invite_emails) == 1
    sent_to, link = invite_emails[0]
    assert sent_to == "invitee@example.com"
    assert "/signup?invite_token=" in link


def test_ops_invite_bad_bearer_rejected(client, ops_token, invite_emails):
    client.post("/waitlist", data={"email": "invitee@example.com"})
    resp = client.post("/ops/waitlist/invite",
                       json={"email": "invitee@example.com"},
                       headers={"Authorization": "Bearer wrong"})
    assert resp.status_code == 401
    assert not invite_emails
    resp = client.post("/ops/waitlist/invite",
                       json={"email": "invitee@example.com"})
    assert resp.status_code == 401


def test_ops_invite_no_webhook_token_fallback(client, monkeypatch,
                                              invite_emails):
    """Unlike POST /poll, the invite endpoint never accepts WEBHOOK_TOKEN."""
    from jobwatch.presentation.http import poll_routes
    monkeypatch.setattr(poll_routes, "POLL_OPS_TOKEN", "")
    client.post("/waitlist", data={"email": "invitee@example.com"})
    resp = client.post(
        "/ops/waitlist/invite", json={"email": "invitee@example.com"},
        headers={"Authorization": f"Bearer {poll_routes.WEBHOOK_TOKEN}"})
    assert resp.status_code == 401
    assert not invite_emails


def test_ops_invite_unknown_email_upserts(client, ops_token, invite_emails):
    """Inviting an address not yet on the waitlist adds it, then invites —
    lets an admin invite anyone directly (see InviteFromWaitlist.execute)."""
    assert wiring.waitlist.get("stranger@example.com") is None
    resp = client.post("/ops/waitlist/invite",
                       json={"email": "stranger@example.com"},
                       headers={"Authorization": f"Bearer {OPS_TOKEN}"})
    assert resp.status_code == 200
    assert resp.json() == {"ok": True, "email": "stranger@example.com"}
    entry = wiring.waitlist.get("stranger@example.com")
    assert entry is not None and entry.invited_at is not None
    assert entry.invite_token_hash
    assert len(invite_emails) == 1
    assert invite_emails[0][0] == "stranger@example.com"


# ---------------------------------------------------------- full invite flow

def test_invited_signup_redeems_token_once(auth_client, cap_one, ops_token,
                                           invite_emails, sent_emails):
    client, _, _ = auth_client
    client.cookies.clear()

    # 1. join the waitlist while the beta is full
    client.post("/waitlist", data={"email": "chosen@example.com"})

    # 2. ops invite -> email carries the raw token in the signup link
    resp = client.post("/ops/waitlist/invite",
                       json={"email": "chosen@example.com"},
                       headers={"Authorization": f"Bearer {OPS_TOKEN}"})
    assert resp.status_code == 200
    _, link = invite_emails[0]
    raw_token = link.split("invite_token=", 1)[1]

    # 3. the emailed link renders the signup form with the token embedded
    resp = client.get(f"/signup?invite_token={raw_token}")
    assert resp.status_code == 200
    assert f'name="invite_token" value="{raw_token}"' in resp.text

    # 4. signup with token + invite code creates the account over the cap
    resp = _signup(client, "chosen@example.com", invite_token=raw_token)
    assert resp.status_code == 200
    assert users_repo.get_user_by_email("chosen@example.com") is not None
    assert sent_emails["confirm"][-1][0] == "chosen@example.com"

    # 5. the waitlist row is consumed — single use
    assert wiring.waitlist.get("chosen@example.com") is None

    # 6. reusing the token (any email) fails: the beta is full again
    resp = _signup(client, "freeloader@example.com", invite_token=raw_token)
    assert resp.status_code == 403
    assert users_repo.get_user_by_email("freeloader@example.com") is None


def test_invited_token_is_email_bound(auth_client, cap_one, ops_token,
                                      invite_emails):
    """A valid token for one address can't sign up a different address."""
    client, _, _ = auth_client
    client.cookies.clear()
    client.post("/waitlist", data={"email": "chosen@example.com"})
    client.post("/ops/waitlist/invite", json={"email": "chosen@example.com"},
                headers={"Authorization": f"Bearer {OPS_TOKEN}"})
    _, link = invite_emails[0]
    raw_token = link.split("invite_token=", 1)[1]
    resp = _signup(client, "impostor@example.com", invite_token=raw_token)
    assert resp.status_code == 403
    assert users_repo.get_user_by_email("impostor@example.com") is None
    # the rightful invitee's token still works afterwards
    resp = _signup(client, "chosen@example.com", invite_token=raw_token)
    assert resp.status_code == 200
    assert users_repo.get_user_by_email("chosen@example.com") is not None


# --------------------------------------------------- SIGNUP_MODE=waitlist
# Per-user single-use invites with no shared code and no beta cap: a valid
# token is required on *every* signup, not just once the cap is reached.

@pytest.fixture()
def waitlist_mode(monkeypatch):
    """SIGNUP_MODE=waitlist (cap off), with the real disposable-email policy
    wired in — same rebuild pattern as open_mode/cap_one."""
    monkeypatch.setattr(config, "SIGNUP_MODE", "waitlist")
    policy = DisposableEmailPolicy()
    wl_sign_up = application.SignUp(
        wiring.users, wiring._email_tokens, wiring._email_sender,
        config.WEBHOOK_TOKEN, wiring.waitlist, beta_cap=0,
        signup_mode="waitlist", email_policy=policy)
    monkeypatch.setattr(wiring, "sign_up", wl_sign_up)
    monkeypatch.setattr(
        wiring, "join_waitlist", application.JoinWaitlist(wiring.waitlist, policy))
    return policy


def _wl_signup(client, email, tos_accepted=True, **extra):
    data = {"display_name": "Wait Lister", "email": email,
            "password": "supersecretpassword"}
    if tos_accepted:
        data["tos_accepted"] = "true"
    data.update(extra)
    return client.post("/signup", data=data)


def test_waitlist_mode_page_no_token_shows_capture(client, waitlist_mode):
    resp = client.get("/signup")
    assert resp.status_code == 200
    assert "Join the waitlist" in resp.text
    assert 'action="/waitlist"' in resp.text


def test_waitlist_mode_landing_shows_waitlist(client, waitlist_mode):
    resp = client.get("/")
    assert "Join waitlist" in resp.text


def test_waitlist_mode_page_with_token_hides_code_shows_tos(client, waitlist_mode):
    resp = client.get("/signup?invite_token=abc123")
    assert resp.status_code == 200
    assert 'name="invite"' not in resp.text  # no shared-code field
    assert 'name="tos_accepted"' in resp.text
    assert 'name="invite_token" value="abc123"' in resp.text


def test_waitlist_mode_signup_without_token_rejected(client, waitlist_mode, sent_emails):
    resp = _wl_signup(client, "notoken@example.com")
    assert resp.status_code == 400
    assert "invalid or has already been used" in resp.text
    assert users_repo.get_user_by_email("notoken@example.com") is None
    assert not sent_emails["confirm"]


def test_waitlist_mode_full_invite_flow(client, waitlist_mode, ops_token,
                                        invite_emails, sent_emails):
    # admin invites an address that never joined the waitlist (upsert)
    resp = client.post("/ops/waitlist/invite", json={"email": "picked@example.com"},
                       headers={"Authorization": f"Bearer {OPS_TOKEN}"})
    assert resp.status_code == 200
    _, link = invite_emails[0]
    raw_token = link.split("invite_token=", 1)[1]

    # redeeming the token (with ToS) creates the account — no shared code
    resp = _wl_signup(client, "picked@example.com", invite_token=raw_token)
    assert resp.status_code == 200, resp.text
    assert users_repo.get_user_by_email("picked@example.com") is not None
    assert wiring.waitlist.get("picked@example.com") is None  # single use

    # reusing the spent token now fails (row gone)
    resp = _wl_signup(client, "second@example.com", invite_token=raw_token)
    assert resp.status_code == 400
    assert users_repo.get_user_by_email("second@example.com") is None


def test_waitlist_mode_requires_tos(client, waitlist_mode, ops_token, invite_emails):
    client.post("/ops/waitlist/invite", json={"email": "notos-wl@example.com"},
                headers={"Authorization": f"Bearer {OPS_TOKEN}"})
    raw_token = invite_emails[0][1].split("invite_token=", 1)[1]
    resp = _wl_signup(client, "notos-wl@example.com", tos_accepted=False,
                      invite_token=raw_token)
    assert resp.status_code == 400
    assert users_repo.get_user_by_email("notos-wl@example.com") is None
