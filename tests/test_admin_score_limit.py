"""Admin per-user evaluate-limit override: the /admin/users/{id}/score-limit
route writes the users column, the entitlement reflects it immediately, and an
empty/non-positive value clears it back to the tier default. require_admin
gating is covered generically in test_admin.py.
"""
from fastapi.testclient import TestClient

from jobwatch import app as app_module
from jobwatch import application
from jobwatch.container import config, wiring
from jobwatch.infrastructure.sqlite import users as users_repo

from .conftest import INVITE_CODE


def _second_user(sent_emails, email="capuser@example.com"):
    other = TestClient(app_module.app)
    resp = other.post("/signup", data={
        "display_name": "Cap User", "email": email,
        "password": "supersecretpassword", "invite": INVITE_CODE,
    })
    assert resp.status_code == 200, resp.text
    token = sent_emails["confirm"][-1][1]
    assert other.get(f"/confirm?token={token}").status_code == 200
    return users_repo.get_user_by_email(email)


def test_set_score_limit_writes_column_and_entitlement(
        auth_client, sent_emails, monkeypatch):
    monkeypatch.setattr(config, "BILLING_ENABLED", True)
    real = application.GetEntitlement(wiring.users, True, wiring.TIER_LIMITS)
    monkeypatch.setattr(wiring, "get_entitlement", real)
    monkeypatch.setattr(wiring, "set_score_limit",
                        application.SetScoreLimit(wiring.users, real))

    client, admin, _pw = auth_client
    users_repo.set_admin(admin["id"], True)
    other = _second_user(sent_emails)

    resp = client.post(f"/admin/users/{other['id']}/score-limit",
                       data={"limit": "777"}, follow_redirects=False)
    assert resp.status_code == 303
    assert "error" not in resp.headers["location"]

    assert users_repo.get_user(other["id"])["score_month_override"] == 777
    ent = wiring.get_entitlement.execute(other["id"])
    assert ent.limits["score_month"] == 777


def test_clear_score_limit_resets_to_default(auth_client, sent_emails, monkeypatch):
    monkeypatch.setattr(config, "BILLING_ENABLED", True)
    real = application.GetEntitlement(wiring.users, True, wiring.TIER_LIMITS)
    monkeypatch.setattr(wiring, "get_entitlement", real)
    monkeypatch.setattr(wiring, "set_score_limit",
                        application.SetScoreLimit(wiring.users, real))

    client, admin, _pw = auth_client
    users_repo.set_admin(admin["id"], True)
    other = _second_user(sent_emails, email="capuser2@example.com")

    client.post(f"/admin/users/{other['id']}/score-limit", data={"limit": "500"})
    assert users_repo.get_user(other["id"])["score_month_override"] == 500

    # Empty field clears the override.
    client.post(f"/admin/users/{other['id']}/score-limit", data={"limit": ""})
    assert users_repo.get_user(other["id"])["score_month_override"] is None
    default = wiring.TIER_LIMITS["free"]["score_month"]
    assert wiring.get_entitlement.execute(other["id"]).limits["score_month"] == default


def test_non_numeric_limit_is_rejected(auth_client, sent_emails):
    client, admin, _pw = auth_client
    users_repo.set_admin(admin["id"], True)
    other = _second_user(sent_emails, email="capuser3@example.com")

    resp = client.post(f"/admin/users/{other['id']}/score-limit",
                       data={"limit": "lots"}, follow_redirects=False)
    assert resp.status_code == 303
    assert "error" in resp.headers["location"]
    assert users_repo.get_user(other["id"])["score_month_override"] is None
