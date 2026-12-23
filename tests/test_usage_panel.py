"""Per-user usage visibility: GetUsageSummary (application layer), GET
/api/usage, and the Settings page's always-shown Usage tab.

billing_on mirrors test_gating.py's fixture (billing "on" without touching
os.environ, still backed by the real wiring.users repo). Evaluations are
metered MONTHLY per tier (the headline plan cap); the premium extras
(tailor/cover/upload/assist) stay daily.
"""
from datetime import datetime, timezone

import pytest

from jobwatch import application
from jobwatch.application.get_usage_summary import GetUsageSummary
from jobwatch.container import config, wiring
from jobwatch.domain import entitlements as ent
from jobwatch.domain.entities import UsageRecord, User
from jobwatch.domain.entitlements import Entitlement

LIMITS = {"tailor": 5, "onboard": 30, "upload": 30, "improve": 100,
          "score": 100, "score_month": 300}


@pytest.fixture()
def billing_on(monkeypatch):
    """Billing "on" without touching os.environ, backed by the real
    wiring.users repo and the real per-tier limits (wiring.TIER_LIMITS)."""
    monkeypatch.setattr(config, "BILLING_ENABLED", True)
    real_get_entitlement = application.GetEntitlement(
        wiring.users, True, wiring.TIER_LIMITS)
    monkeypatch.setattr(wiring, "get_entitlement", real_get_entitlement)
    real_get_usage_summary = application.GetUsageSummary(
        wiring.users, wiring.usage, real_get_entitlement, wiring.credit_manager)
    monkeypatch.setattr(wiring, "get_usage_summary", real_get_usage_summary)
    return real_get_entitlement


# --------------------------------------------------------- GetUsageSummary (unit)

class _FakeUsers:
    def __init__(self, users=None):
        self._by_id = {u.id: u for u in (users or [])}

    def get_user(self, user_id):
        return self._by_id.get(user_id)


class _FakeUsageRepo:
    def __init__(self, records=None):
        self._records = records or []

    def list_for_user(self, user_id):
        return [r for r in self._records if r.user_id == user_id]


class _StubEntitlement:
    def __init__(self, limits, tier=ent.TIER_PREMIUM):
        self._limits = limits
        self._tier = tier

    def execute(self, user_id):
        return Entitlement(active=True, plan="x", tier=self._tier,
                           limits=self._limits)


class _FakeCredit:
    def __init__(self, info=None):
        self._info = info
        self.calls = []

    def key_info(self, key_hash):
        self.calls.append(key_hash)
        return self._info


def _user(**over):
    fields = dict(id="u1", email="jane@example.com", password_hash="x")
    fields.update(over)
    return User(**fields)


def _today() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _this_month() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m")


def test_get_usage_summary_counts_monthly_tools_and_evals():
    records = [
        UsageRecord(user_id="u1", day=_this_month(), kind="tailor", count=3),
        UsageRecord(user_id="u1", day="2000-01", kind="tailor", count=99),  # other month, ignored
        UsageRecord(user_id="u1", day=_this_month(), kind="score", count=7),
        UsageRecord(user_id="u2", day=_this_month(), kind="tailor", count=42),
    ]
    uc = GetUsageSummary(_FakeUsers([_user()]), _FakeUsageRepo(records),
                         _StubEntitlement(LIMITS), _FakeCredit(None))
    result = uc.execute("u1")

    assert result.usage["tailor"].used_this_month == 3
    assert result.usage["tailor"].limit == LIMITS["tailor"]
    assert result.usage["onboard"].used_this_month == 0
    assert set(result.usage) == {"tailor", "onboard", "upload", "improve"}
    # evaluations are monthly + carry the tier
    assert result.evaluations.used_this_month == 7
    assert result.evaluations.limit == LIMITS["score_month"]
    assert result.tier == ent.TIER_PREMIUM


def test_get_usage_summary_free_tier_zero_paid_tools_small_eval_cap():
    free_limits = {"tailor": 0, "onboard": 30, "upload": 30, "improve": 0,
                   "score": 3000, "score_month": 250}
    uc = GetUsageSummary(_FakeUsers([_user()]), _FakeUsageRepo([]),
                         _StubEntitlement(free_limits, ent.TIER_FREE), _FakeCredit(None))
    result = uc.execute("u1")
    # paid tools 0 on Free, onboarding/import available
    assert result.usage["tailor"].limit == 0
    assert result.usage["improve"].limit == 0
    assert result.usage["onboard"].limit == 30
    assert result.usage["upload"].limit == 30
    assert result.evaluations.limit == 250
    assert result.tier == ent.TIER_FREE


def test_get_usage_summary_spend_none_without_key_hash():
    uc = GetUsageSummary(_FakeUsers([_user(openrouter_key_hash=None)]),
                         _FakeUsageRepo([]), _StubEntitlement(LIMITS),
                         _FakeCredit({"usage": 1.0, "limit": 5.0}))
    assert uc.execute("u1").spend is None


def test_get_usage_summary_spend_passthrough_when_key_hash_present():
    credit = _FakeCredit({"usage": 2.5, "limit": 5.0})
    uc = GetUsageSummary(
        _FakeUsers([_user(openrouter_premium_key_hash="hash123")]),
        _FakeUsageRepo([]), _StubEntitlement(LIMITS), credit)
    result = uc.execute("u1")
    assert result.spend == {"usage": 2.5, "limit": 5.0}
    assert credit.calls == ["hash123"]


def test_get_usage_summary_unknown_user_still_returns_limits_no_crash():
    uc = GetUsageSummary(_FakeUsers([]), _FakeUsageRepo([]),
                         _StubEntitlement(LIMITS), _FakeCredit(None))
    result = uc.execute("ghost")
    assert result.usage["tailor"].limit == LIMITS["tailor"]
    assert result.spend is None


# ---------------------------------------------------------------- GET /api/usage

def test_api_usage_zero_for_fresh_user(auth_client):
    """Billing off -> Premium (comped) limits."""
    client, _user, _pw = auth_client
    resp = client.get("/api/usage")
    assert resp.status_code == 200
    body = resp.json()
    assert body["usage"]["tailor"] == {"used_this_month": 0, "limit": config.TAILOR_MONTHLY_PREMIUM}
    assert body["usage"]["improve"] == {"used_this_month": 0, "limit": config.IMPROVE_MONTHLY_PREMIUM}
    assert body["usage"]["onboard"] == {"used_this_month": 0, "limit": config.ONBOARD_MONTHLY}
    assert body["evaluations"] == {"used_this_month": 0, "limit": config.PREMIUM_SCORE_MONTHLY}
    assert body["tier"] == ent.TIER_PREMIUM
    assert body["spend"] is None


def test_api_usage_requires_login(client):
    resp = client.get("/api/usage", follow_redirects=False)
    assert resp.status_code in (303, 401)


def test_api_usage_reflects_bump_usage(auth_client):
    client, user, _pw = auth_client
    wiring.usage.bump_usage_monthly(user["id"], "tailor", limit=config.TAILOR_MONTHLY_PREMIUM)
    wiring.usage.bump_usage_monthly(user["id"], "tailor", limit=config.TAILOR_MONTHLY_PREMIUM)
    resp = client.get("/api/usage")
    assert resp.status_code == 200
    assert resp.json()["usage"]["tailor"]["used_this_month"] == 2


def test_api_usage_reflects_monthly_evaluations(auth_client):
    client, user, _pw = auth_client
    wiring.usage.bump_usage_monthly(user["id"], "score", limit=100)
    resp = client.get("/api/usage")
    assert resp.status_code == 200
    assert resp.json()["evaluations"]["used_this_month"] == 1


def test_api_usage_billing_on_free_user_paid_tools_zero(auth_client, billing_on):
    client, _user, _pw = auth_client
    # A freshly-signed-up user is plan="none"/tier="free": paid tools 0, but
    # onboarding/import available and a real (small) monthly eval cap.
    resp = client.get("/api/usage")
    assert resp.status_code == 200
    body = resp.json()
    assert body["usage"]["tailor"]["limit"] == 0     # no tailoring/cover
    assert body["usage"]["improve"]["limit"] == 0    # no Improve With AI
    assert body["usage"]["onboard"]["limit"] == config.ONBOARD_MONTHLY
    assert body["usage"]["upload"]["limit"] == config.UPLOAD_MONTHLY
    assert body["evaluations"]["limit"] == config.FREE_SCORE_MONTHLY
    assert body["tier"] == ent.TIER_FREE


def test_api_usage_spend_present_with_stubbed_key_info(auth_client, monkeypatch):
    from jobwatch.infrastructure.sqlite import users as users_repo
    client, user, _pw = auth_client
    # spend now reflects the premium (extras) key, not the eval key
    users_repo.set_openrouter_premium_key(user["id"], "sk-or-fake", "hash123")

    def fake_key_info(key_hash):
        return {"usage": 1.23, "limit": 5.0} if key_hash == "hash123" else None

    monkeypatch.setattr(wiring.credit_manager, "key_info", fake_key_info)
    resp = client.get("/api/usage")
    assert resp.status_code == 200
    assert resp.json()["spend"] == {"usage": 1.23, "limit": 5.0}


# ----------------------------------------------------------- settings Usage tab

def test_settings_page_has_usage_section_billing_off(auth_client):
    client, _user, _pw = auth_client
    resp = client.get("/settings")
    assert resp.status_code == 200
    assert 'id="tab-usage"' in resp.text
    assert 'data-tab="usage"' in resp.text
    assert "Evaluations this month" in resp.text
    assert "Tailored resumes &amp; cover letters" in resp.text
    # billing off → Premium (comped): the shared doc counter shows its cap
    assert f"/ {config.TAILOR_MONTHLY_PREMIUM}" in resp.text


def test_settings_page_has_usage_section_billing_on(auth_client, billing_on):
    client, _user, _pw = auth_client
    resp = client.get("/settings")
    assert resp.status_code == 200
    assert 'id="tab-usage"' in resp.text
    assert "Evaluations this month" in resp.text


def test_settings_page_usage_section_never_shows_spend(
        auth_client, monkeypatch):
    """Month-to-date spend is intentionally not surfaced to the user."""
    client, user, _pw = auth_client
    wiring.users.set_openrouter_key(user["id"], "sk-or-fake", "hash456")
    monkeypatch.setattr(wiring.credit_manager, "key_info",
                        lambda key_hash: {"usage": 0.5, "limit": 5.0})
    resp = client.get("/settings")
    assert resp.status_code == 200
    assert "Month-to-date spend" not in resp.text
