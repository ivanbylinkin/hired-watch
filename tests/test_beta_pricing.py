"""Beta mode + the public pricing page.

Covers: the logged-out /pricing page renders the tiers with signup CTAs; the
"free during beta" banner shows on the landing + pricing pages when the
beta_mode KV is active; the admin beta toggle writes the KV; and the admin
announce route fires the all-users broadcast.
"""
import pytest

from jobwatch import application
from jobwatch.container import config, wiring
from jobwatch.infrastructure.sqlite import users as users_repo


@pytest.fixture()
def billing_on(monkeypatch):
    monkeypatch.setattr(config, "BILLING_ENABLED", True)
    real = application.GetEntitlement(
        wiring.users, True, wiring.TIER_LIMITS,
        beta_active=lambda: bool(
            (wiring.poll_state.get_kv("beta_mode") or {}).get("active")))
    monkeypatch.setattr(wiring, "get_entitlement", real)
    return real


# ------------------------------------------------------- public pricing page

def test_public_pricing_shows_tiers_and_signup_ctas(client, billing_on):
    resp = client.get("/pricing")
    assert resp.status_code == 200
    body = resp.text
    assert "Free" in body and "Basic" in body and "Premium" in body
    # Logged-out CTAs create an account first (no Stripe JS in the page).
    assert 'href="/signup"' in body
    assert 'href="/signup?intent=trial"' in body
    assert "jwStartCheckout" not in body


def test_pricing_redirects_home_when_billing_off(client, monkeypatch):
    monkeypatch.setattr(config, "BILLING_ENABLED", False)
    resp = client.get("/pricing", follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] == "/"


# ------------------------------------------------------------- beta banner

def test_pricing_beta_blocks_buttons_and_shows_zero_price(client, billing_on):
    wiring.poll_state.set_kv("beta_mode", {"active": True, "ends_at": ""})
    body = client.get("/pricing").text
    assert "Free while we're in beta" in body          # banner (pricing only)
    assert "Unlocked in beta" in body                  # every CTA is blocked
    assert "cta blocked" in body
    assert '<span class="num">$0</span>' in body        # $0, no potential price shown
    assert "Free in beta" in body                      # little beta tag
    assert "jwStartCheckout" not in body               # no live checkout button


def test_settings_billing_tab_mirrors_beta(client, billing_on):
    """A logged-in user's Settings > Billing tab shows the same beta treatment
    as /pricing: banner, $0 prices, blocked plan-change CTAs."""
    from jobwatch.presentation.html import settings_ui
    beta = settings_ui._billing_section_html(
        dict(tier="premium", plan="comped", has_subscription=False, beta=True))
    assert "Free while we're in beta" in beta
    assert "Unlocked in beta" in beta and '<span class="num">$0</span>' in beta
    plain = settings_ui._billing_section_html(
        dict(tier="free", plan="none", has_subscription=False, beta=False))
    assert "Free while we're in beta" not in plain
    assert "Change plan" in plain


def test_pricing_beta_anon_shows_create_account_cta(client, billing_on):
    wiring.poll_state.set_kv("beta_mode", {"active": True, "ends_at": ""})
    body = client.get("/pricing").text                 # logged out
    assert "Create your free account" in body
    assert 'class="price-beta-cta"' in body


def test_landing_never_shows_beta_banner(client):
    """The beta notice lives only on /pricing now — the landing page must not
    surface it even when beta is active."""
    wiring.poll_state.set_kv(
        "beta_mode", {"active": True, "ends_at": "2099-01-01T00:00Z"})
    assert "Free while we're in beta" not in client.get("/").text


def test_no_beta_banner_when_inactive(client, billing_on):
    wiring.poll_state.set_kv("beta_mode", {"active": False, "ends_at": ""})
    body = client.get("/pricing").text
    assert "Free while we're in beta" not in body
    assert "Unlocked in beta" not in body


# ------------------------------------------------------- admin beta toggle

def test_admin_beta_toggle_on_writes_kv(auth_client):
    client, admin, _pw = auth_client
    users_repo.set_admin(admin["id"], True)
    resp = client.post("/admin/beta",
                       data={"active": "1", "ends_at": "2099-06-01T00:00"},
                       follow_redirects=False)
    assert resp.status_code == 303
    assert "error" not in resp.headers["location"]
    kv = wiring.poll_state.get_kv("beta_mode")
    assert kv["active"] is True
    assert kv["ends_at"] == "2099-06-01T00:00:00Z"


def test_admin_beta_toggle_off(auth_client):
    client, admin, _pw = auth_client
    users_repo.set_admin(admin["id"], True)
    wiring.poll_state.set_kv("beta_mode", {"active": True, "ends_at": ""})
    client.post("/admin/beta", data={"active": "0", "ends_at": ""})
    assert wiring.poll_state.get_kv("beta_mode")["active"] is False


def test_admin_beta_bad_date_rejected(auth_client):
    client, admin, _pw = auth_client
    users_repo.set_admin(admin["id"], True)
    resp = client.post("/admin/beta",
                       data={"active": "1", "ends_at": "not-a-date"},
                       follow_redirects=False)
    assert "error" in resp.headers["location"]


# ------------------------------------------------------- admin announce

def test_admin_announce_fires_broadcast(auth_client, monkeypatch):
    client, admin, _pw = auth_client
    users_repo.set_admin(admin["id"], True)

    calls = []

    class FakeNotify:
        def execute(self, title, body, **_kw):
            calls.append((title, body))
            return application.NotifyAllUsersResult(scanned=1, reached=1)

    monkeypatch.setattr(wiring, "notify_all_users", FakeNotify())
    resp = client.post("/admin/announce",
                       data={"title": "Beta ending", "body": "Move to Free."},
                       follow_redirects=False)
    assert resp.status_code == 303
    # BackgroundTasks run after the response is returned by the TestClient.
    assert calls == [("Beta ending", "Move to Free.")]


def test_admin_announce_uses_defaults_when_blank(auth_client, monkeypatch):
    client, admin, _pw = auth_client
    users_repo.set_admin(admin["id"], True)
    calls = []

    class FakeNotify:
        def execute(self, title, body, **_kw):
            calls.append((title, body))
            return application.NotifyAllUsersResult()

    monkeypatch.setattr(wiring, "notify_all_users", FakeNotify())
    client.post("/admin/announce", data={"title": "", "body": ""})
    assert len(calls) == 1
    title, body = calls[0]
    assert title and body   # non-empty defaults supplied
