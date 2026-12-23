"""Shutdown mode (container/sunset.py): off by default, closes signups once
SUNSET_DATE is set, and stops polling and AI features after it passes."""
from datetime import datetime, timedelta, timezone

import pytest

from jobwatch.container import config, sunset, wiring
from jobwatch.presentation.http import _poll_guard

TODAY = datetime.now(timezone.utc).date()


@pytest.fixture()
def closing(monkeypatch):
    monkeypatch.setattr(config, "SUNSET_DATE", TODAY + timedelta(days=30))


@pytest.fixture()
def ended(monkeypatch):
    monkeypatch.setattr(config, "SUNSET_DATE", TODAY - timedelta(days=1))


def test_off_by_default(client):
    assert not sunset.closing() and not sunset.ended()
    assert "shutting down" not in client.get("/").text
    assert 'action="/signup"' in client.get("/signup").text


def test_last_day_still_has_service(monkeypatch):
    monkeypatch.setattr(config, "SUNSET_DATE", TODAY)
    assert sunset.closing() and not sunset.ended()


def test_closing_home_page_announces_and_links_source(client, closing):
    body = client.get("/").text
    assert "shutting down" in body
    assert sunset.date_text() in body
    assert config.SOURCE_URL in body
    assert 'href="/signup"' not in body


@pytest.mark.parametrize("path", ["/signup", "/signup?invite_token=x", "/pricing"])
def test_closing_redirects_new_customer_pages(client, closing, path):
    resp = client.get(path, follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] == "/"


@pytest.mark.parametrize("path", ["/signup", "/waitlist", "/billing/checkout"])
def test_closing_refuses_new_customer_posts(client, closing, path):
    assert client.post(path, data={"email": "a@example.com"}).status_code == 410
    assert wiring.users.count_users() == 0


def test_closing_keeps_service_for_existing_users(auth_client, closing):
    auth_client = auth_client[0]
    body = auth_client.get("/").text
    assert "The last day is" in body and "/api/account/export" in body
    assert auth_client.post("/poll/pause").status_code == 200


def test_ended_stops_features_but_keeps_export(auth_client, ended):
    auth_client = auth_client[0]
    assert auth_client.post("/poll/pause").status_code == 410
    assert auth_client.post("/tailor/abc").status_code == 410
    assert auth_client.put("/api/profile", json={}).status_code == 410
    assert "shut down on" in auth_client.get("/").text
    assert auth_client.get("/api/account/export").status_code == 200


def test_ended_keeps_login_and_delete_reachable(client, ended):
    assert client.get("/login").status_code == 200
    assert client.post("/login", data={"email": "a@example.com",
                                       "password": "wrong"}).status_code == 401
    assert client.post("/api/account/delete",
                       json={"password": "x"}).status_code == 401


def test_poll_runs_until_ended(monkeypatch, closing):
    calls = []

    class FakeCycle:
        def execute(self):
            calls.append(1)

    monkeypatch.setattr(wiring, "run_poll_cycle", FakeCycle())
    _poll_guard._guarded_poll()
    assert calls == [1]
    monkeypatch.setattr(config, "SUNSET_DATE", TODAY - timedelta(days=1))
    _poll_guard._guarded_poll()
    assert calls == [1]


def test_legal_pages_and_sitemap_follow_shutdown(client, closing):
    for path in ("/terms", "/privacy"):
        assert "Service shutdown" in client.get(path).text
    xml = client.get("/sitemap.xml").text
    assert "/signup" not in xml and "/pricing" not in xml
