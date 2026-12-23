"""POST /poll ops-token auth (see jobwatch/presentation/http/poll_routes.py
and container/config.py's POLL_OPS_TOKEN). Covers the Phase 0 ops-token
split: POLL_OPS_TOKEN takes priority when set; WEBHOOK_TOKEN (the invite
code) is still accepted as a fallback so existing deployments keep working
through the transition.
"""
from jobwatch.presentation.http import poll_routes


def test_poll_ops_token_accepted(client, monkeypatch):
    monkeypatch.setattr(poll_routes, "POLL_OPS_TOKEN", "ops-secret")
    resp = client.post("/poll", headers={"Authorization": "Bearer ops-secret"})
    assert resp.status_code == 200
    assert resp.text == "poll started"


def test_poll_wrong_token_rejected(client, monkeypatch):
    monkeypatch.setattr(poll_routes, "POLL_OPS_TOKEN", "ops-secret")
    resp = client.post("/poll", headers={"Authorization": "Bearer nope"})
    assert resp.status_code == 401


def test_poll_missing_authorization_rejected(client, monkeypatch):
    monkeypatch.setattr(poll_routes, "POLL_OPS_TOKEN", "ops-secret")
    resp = client.post("/poll")
    assert resp.status_code == 401


def test_poll_ops_token_unset_falls_back_to_webhook_token(client, monkeypatch, caplog):
    """When POLL_OPS_TOKEN isn't configured, the legacy WEBHOOK_TOKEN
    (already set to 'test-invite' by conftest) still authorizes /poll, with
    a warning logged pointing at setting POLL_OPS_TOKEN."""
    monkeypatch.setattr(poll_routes, "POLL_OPS_TOKEN", "")
    with caplog.at_level("WARNING", logger="jobwatch.presentation.poll_routes"):
        resp = client.post(
            "/poll", headers={"Authorization": f"Bearer {poll_routes.WEBHOOK_TOKEN}"})
    assert resp.status_code == 200
    assert any("POLL_OPS_TOKEN" in r.message for r in caplog.records)


def test_poll_ops_token_unset_and_wrong_webhook_token_rejected(client, monkeypatch):
    monkeypatch.setattr(poll_routes, "POLL_OPS_TOKEN", "")
    resp = client.post("/poll", headers={"Authorization": "Bearer totally-wrong"})
    assert resp.status_code == 401


def test_poll_both_tokens_unset_rejected(client, monkeypatch):
    monkeypatch.setattr(poll_routes, "POLL_OPS_TOKEN", "")
    monkeypatch.setattr(poll_routes, "WEBHOOK_TOKEN", "")
    resp = client.post("/poll", headers={"Authorization": "Bearer anything"})
    assert resp.status_code == 401
