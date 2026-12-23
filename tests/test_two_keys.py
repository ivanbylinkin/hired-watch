"""The two-per-user OpenRouter keys: a cheap EVAL key and an expensive EXTRAS
(premium) key, provisioned independently with their own caps and columns, so
tailoring can never starve evaluations.
"""
import json

import responses

from jobwatch.infrastructure.openrouter import credit
from jobwatch.infrastructure.sqlite import users as users_repo

KEYS_URL = "https://openrouter.ai/api/v1/keys/"


def _stub_key_creation():
    created = []

    def cb(request):
        body = json.loads(request.body)
        created.append(body)
        return (200, {"Content-Type": "application/json"},
                json.dumps({"key": f"sk-{body['name']}",
                            "data": {"hash": f"h-{body['name']}"}}))

    responses.add_callback(responses.POST, KEYS_URL, callback=cb)
    return created


@responses.activate
def test_two_keys_provisioned_with_independent_caps(fresh_db, monkeypatch):
    monkeypatch.setattr(credit, "ENABLED", True)
    monkeypatch.setattr(credit, "MANAGEMENT_KEY", "mgmt")
    created = _stub_key_creation()
    users_repo.create_user("u1", "u1@x.com", "h", "U", "topic", "tok")

    eval_key = credit.resolve_key("u1")
    prem_key = credit.resolve_premium_key("u1")

    # distinct keys, provisioned once each with their own caps
    assert eval_key != prem_key
    assert len(created) == 2
    assert sorted(c["limit"] for c in created) == sorted(
        [credit.EVAL_LIMIT, credit.PREMIUM_LIMIT])
    # the premium key's name is suffixed so they're distinguishable in Stripe/OR
    assert any(c["name"].endswith("-premium") for c in created)
    assert not all(c["name"].endswith("-premium") for c in created)

    # stored in separate columns
    assert users_repo.get_openrouter_key("u1") == eval_key
    assert users_repo.get_openrouter_premium_key("u1") == prem_key


@responses.activate
def test_resolve_does_not_reprovision(fresh_db, monkeypatch):
    monkeypatch.setattr(credit, "ENABLED", True)
    monkeypatch.setattr(credit, "MANAGEMENT_KEY", "mgmt")
    created = _stub_key_creation()
    users_repo.create_user("u1", "u1@x.com", "h", "U", "topic", "tok")

    first = credit.resolve_premium_key("u1")
    again = credit.resolve_premium_key("u1")
    assert first == again
    assert len(created) == 1   # only provisioned once


def test_disabled_returns_shared_key_for_both(monkeypatch):
    monkeypatch.setattr(credit, "ENABLED", False)
    monkeypatch.setattr(credit.config, "OPENROUTER_API_KEY", "shared-key")
    assert credit.resolve_key("u1") == "shared-key"
    assert credit.resolve_premium_key("u1") == "shared-key"
