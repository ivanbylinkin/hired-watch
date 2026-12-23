"""Behavior-level smoke tests for the signup / confirm / login flow.

These exercise the HTTP API exactly as a browser would, so a restructure
that keeps the same routes and semantics keeps these green.
"""
from jobwatch.infrastructure.sqlite import users as users_repo
from jobwatch.presentation.http._auth import SESSION_COOKIE

from .conftest import INVITE_CODE


def test_signup_wrong_invite_is_rejected(client, sent_emails):
    resp = client.post("/signup", data={
        "display_name": "Bad Actor",
        "email": "nope@example.com",
        "password": "supersecretpassword",
        "invite": "totally-wrong-code",
    })
    assert resp.status_code == 400
    assert "Invalid invite code" in resp.text
    assert users_repo.get_user_by_email("nope@example.com") is None
    assert not sent_emails["confirm"]


def test_signup_short_password_is_rejected(client):
    resp = client.post("/signup", data={
        "display_name": "Short Pw",
        "email": "shortpw@example.com",
        "password": "short1",
        "invite": INVITE_CODE,
    })
    assert resp.status_code == 400
    assert "at least 10 characters" in resp.text
    assert users_repo.get_user_by_email("shortpw@example.com") is None


def test_signup_correct_invite_creates_unconfirmed_account(client, sent_emails):
    resp = client.post("/signup", data={
        "display_name": "New User",
        "email": "newuser@example.com",
        "password": "supersecretpassword",
        "invite": INVITE_CODE,
    })
    assert resp.status_code == 200
    user = users_repo.get_user_by_email("newuser@example.com")
    assert user is not None
    assert user["email_confirmed_at"] is None
    assert len(sent_emails["confirm"]) == 1
    sent_to, _token = sent_emails["confirm"][0]
    assert sent_to == "newuser@example.com"


def test_login_before_confirm_is_blocked(client, sent_emails):
    client.post("/signup", data={
        "display_name": "Not Yet",
        "email": "notyet@example.com",
        "password": "supersecretpassword",
        "invite": INVITE_CODE,
    })
    resp = client.post("/login", data={
        "email": "notyet@example.com",
        "password": "supersecretpassword",
    })
    assert resp.status_code == 200  # check-email page, not a session
    assert SESSION_COOKIE not in resp.cookies


def test_confirm_sets_session_cookie(client, sent_emails):
    client.post("/signup", data={
        "display_name": "Confirm Me",
        "email": "confirmme@example.com",
        "password": "supersecretpassword",
        "invite": INVITE_CODE,
    })
    token = sent_emails["confirm"][-1][1]
    resp = client.get(f"/confirm?token={token}")
    assert resp.status_code == 200
    assert SESSION_COOKIE in resp.cookies
    user = users_repo.get_user_by_email("confirmme@example.com")
    assert user["email_confirmed_at"] is not None


def test_confirm_with_bad_token_fails(client):
    resp = client.get("/confirm?token=not-a-real-token")
    assert resp.status_code == 400
    assert SESSION_COOKIE not in resp.cookies


def test_login_after_confirm_sets_cookie(client, sent_emails):
    client.post("/signup", data={
        "display_name": "Login Me",
        "email": "loginme@example.com",
        "password": "supersecretpassword",
        "invite": INVITE_CODE,
    })
    token = sent_emails["confirm"][-1][1]
    client.get(f"/confirm?token={token}")
    client.cookies.clear()  # confirm already logged us in; test /login on its own

    resp = client.post("/login", data={
        "email": "loginme@example.com",
        "password": "supersecretpassword",
    }, follow_redirects=False)
    assert resp.status_code == 303
    assert SESSION_COOKIE in resp.cookies


def test_login_wrong_password_rejected(client, sent_emails):
    client.post("/signup", data={
        "display_name": "Wrong Pw",
        "email": "wrongpw@example.com",
        "password": "supersecretpassword",
        "invite": INVITE_CODE,
    })
    token = sent_emails["confirm"][-1][1]
    client.get(f"/confirm?token={token}")
    client.cookies.clear()

    resp = client.post("/login", data={
        "email": "wrongpw@example.com",
        "password": "totally-wrong-password",
    })
    assert resp.status_code == 401
    assert SESSION_COOKIE not in resp.cookies


def test_dashboard_without_cookie_shows_public_landing(client):
    resp = client.get("/")
    assert resp.status_code == 200
    assert "hired watch" in resp.text.lower()


def test_dashboard_with_cookie_shows_authenticated_dashboard(auth_client):
    client, user, _password = auth_client
    resp = client.get("/")
    assert resp.status_code == 200
    assert user["display_name"] in resp.text or "welcome" in resp.text.lower() \
        or "Set up your search" in resp.text or "criteria" in resp.text.lower()
