"""Entitlement gating: GetEntitlement (application layer), the premium-only
402 gate on the LLM-extra routes, that Free users can still configure/poll,
and the quota-limit-flows-through-the-command wiring.

Route-level tests need billing "on" without touching os.environ (config.
BILLING_ENABLED is derived once, at import, from STRIPE_SECRET_KEY) — the
`billing_on` fixture monkeypatches container.config.BILLING_ENABLED (read
live by presentation/http/_shared.py's require_feature and the dashboard/
settings/welcome routes) and swaps wiring.get_entitlement for a real
GetEntitlement instance built with billing_enabled=True, still backed by the
real wiring.users repo so a route's `wiring.get_entitlement.execute(...)` sees
the same db state client requests do.

Every auth_client's freshly-signed-up user starts on plan="none"/tier="free"
(see domain.entities.User defaults) — i.e. the Free tier once billing is on,
which is usable (searches/scoring) but has none of the premium extras.
"""
import pytest

from jobwatch import application
from jobwatch.container import config, wiring
from jobwatch.domain import entitlements as ent
from jobwatch.domain.entitlements import Entitlement

# Use the real per-tier limits so the new keys (searches/onboard/improve/etc.)
# are all present and match config.
TIER_LIMITS = wiring.TIER_LIMITS
FREE = TIER_LIMITS[ent.TIER_FREE]
BASIC = TIER_LIMITS[ent.TIER_BASIC]
PREMIUM = TIER_LIMITS[ent.TIER_PREMIUM]


@pytest.fixture()
def billing_on(monkeypatch):
    """Flip billing "on" for the duration of a test: config.BILLING_ENABLED
    True, and wiring.get_entitlement rebuilt with billing_enabled=True (still
    reading the real wiring.users repo, so it reflects whatever the test does
    to a user's plan/tier via wiring.users.set_plan / set_tier)."""
    monkeypatch.setattr(config, "BILLING_ENABLED", True)
    real_get_entitlement = application.GetEntitlement(
        wiring.users, True, TIER_LIMITS)
    monkeypatch.setattr(wiring, "get_entitlement", real_get_entitlement)
    # The dashboard upsell banner reads get_usage_summary too — rebuild it on
    # the billing-on entitlement so both agree on the user's tier/limits.
    monkeypatch.setattr(wiring, "get_usage_summary", application.GetUsageSummary(
        wiring.users, wiring.usage, real_get_entitlement, wiring.credit_manager))
    return real_get_entitlement


# ------------------------------------------------------- GetEntitlement (unit)

class FakeUsers:
    def __init__(self, users=None):
        self._by_id = {u.id: u for u in (users or [])}

    def get_user(self, user_id):
        return self._by_id.get(user_id)


def _user(**over):
    from jobwatch.domain.entities import User
    fields = dict(id="u1", email="jane@example.com", password_hash="x",
                 plan="none", tier="free", is_admin=0)
    fields.update(over)
    return User(**fields)


def test_get_entitlement_billing_disabled_is_premium_comped():
    uc = application.GetEntitlement(FakeUsers([_user(plan="none")]), False, TIER_LIMITS)
    result = uc.execute("u1")
    assert result == Entitlement(active=True, plan=ent.PLAN_COMPED,
                                 tier=ent.TIER_PREMIUM, limits=PREMIUM)


def test_get_entitlement_active_premium_defers_to_stored_tier():
    uc = application.GetEntitlement(
        FakeUsers([_user(plan=ent.PLAN_ACTIVE, tier=ent.TIER_PREMIUM)]), True, TIER_LIMITS)
    result = uc.execute("u1")
    assert result.active is True
    assert result.tier == ent.TIER_PREMIUM
    assert result.limits == PREMIUM


def test_get_entitlement_none_plan_gets_free_floor_not_zero():
    uc = application.GetEntitlement(FakeUsers([_user(plan=ent.PLAN_NONE)]), True, TIER_LIMITS)
    result = uc.execute("u1")
    assert result.active is False
    assert result.tier == ent.TIER_FREE
    assert result.limits == FREE   # usable floor, not all-zeros


def test_get_entitlement_unknown_user_is_free_floor_not_a_crash():
    uc = application.GetEntitlement(FakeUsers([]), True, TIER_LIMITS)
    result = uc.execute("ghost")
    assert result.active is False
    assert result.tier == ent.TIER_FREE
    assert result.limits == FREE


# ------------------------------------------------ GetEntitlement caching (unit)

class CountingUsers(FakeUsers):
    """FakeUsers that counts get_user reads and lets a test mutate a plan/tier,
    mirroring UserRepo.set_plan/set_tier so the cache-invalidation use cases can
    run against it."""
    def __init__(self, users=None):
        super().__init__(users)
        self.reads = 0

    def get_user(self, user_id):
        self.reads += 1
        return super().get_user(user_id)

    def set_plan(self, user_id, plan, *_a):
        self._by_id[user_id].plan = plan

    def set_tier(self, user_id, tier):
        self._by_id[user_id].tier = tier


def test_cache_collapses_repeated_reads():
    users = CountingUsers([_user(plan=ent.PLAN_ACTIVE, tier=ent.TIER_PREMIUM)])
    uc = application.GetEntitlement(users, True, TIER_LIMITS, cache_ttl_seconds=900)
    for _ in range(5):
        assert uc.execute("u1").tier == ent.TIER_PREMIUM
    assert users.reads == 1  # 5 resolves, 1 db read


def test_ttl_zero_disables_cache():
    users = CountingUsers([_user(plan=ent.PLAN_ACTIVE, tier=ent.TIER_PREMIUM)])
    uc = application.GetEntitlement(users, True, TIER_LIMITS)  # ttl default 0
    uc.execute("u1"); uc.execute("u1")
    assert users.reads == 2  # no caching -> one read each


def test_billing_off_never_reads_and_ignores_cache():
    users = CountingUsers([_user()])
    uc = application.GetEntitlement(users, False, TIER_LIMITS, cache_ttl_seconds=900)
    assert uc.execute("u1").tier == ent.TIER_PREMIUM
    assert users.reads == 0  # constant entitlement, no db touch


def test_cache_expires_after_ttl(monkeypatch):
    clock = {"t": 1000.0}
    monkeypatch.setattr(application.get_entitlement.time, "monotonic",
                        lambda: clock["t"])
    users = CountingUsers([_user(plan=ent.PLAN_ACTIVE, tier=ent.TIER_PREMIUM)])
    uc = application.GetEntitlement(users, True, TIER_LIMITS, cache_ttl_seconds=60)
    uc.execute("u1")
    clock["t"] += 30           # still fresh
    uc.execute("u1")
    assert users.reads == 1
    clock["t"] += 31           # past the 60s ttl
    uc.execute("u1")
    assert users.reads == 2


def test_invalidate_forces_refresh():
    # Inactive plan floors to FREE regardless of stored tier; activating the
    # plan is what changes the entitlement.
    users = CountingUsers([_user(plan=ent.PLAN_NONE, tier=ent.TIER_PREMIUM)])
    uc = application.GetEntitlement(users, True, TIER_LIMITS, cache_ttl_seconds=900)
    assert uc.execute("u1").active is False       # PLAN_NONE -> free floor
    users.set_plan("u1", ent.PLAN_ACTIVE)         # direct write, cache now stale
    assert uc.execute("u1").active is False        # still cached
    uc.invalidate("u1")
    refreshed = uc.execute("u1")
    assert refreshed.active is True and refreshed.tier == ent.TIER_PREMIUM


def test_comp_user_invalidates_entitlement():
    """CompUser must drop the cached entitlement so the grant is visible at once,
    not after the TTL — otherwise an admin comps a user who stays gated."""
    users = CountingUsers([_user(plan=ent.PLAN_NONE, tier=ent.TIER_FREE)])
    uc = application.GetEntitlement(users, True, TIER_LIMITS, cache_ttl_seconds=900)
    uc.execute("u1")  # prime the cache with the pre-comp (inactive) entitlement
    application.CompUser(users, uc).execute("u1")
    assert uc.execute("u1").plan == ent.PLAN_COMPED


# ------------------------------------------- per-user score_month override (unit)

def test_score_month_override_replaces_tier_cap():
    orig = FREE["score_month"]
    users = FakeUsers([_user(plan=ent.PLAN_NONE, score_month_override=999)])
    uc = application.GetEntitlement(users, True, TIER_LIMITS)
    r = uc.execute("u1")
    assert r.tier == ent.TIER_FREE           # tier unchanged
    assert r.limits["score_month"] == 999    # cap overridden
    # never mutate the shared tier_limits dict — Free's real cap is intact
    assert FREE["score_month"] == orig
    assert TIER_LIMITS[ent.TIER_FREE]["score_month"] == orig


def test_none_override_uses_tier_default():
    users = FakeUsers([_user(plan=ent.PLAN_NONE, score_month_override=None)])
    uc = application.GetEntitlement(users, True, TIER_LIMITS)
    assert uc.execute("u1").limits["score_month"] == FREE["score_month"]


# ---------------------------------------------------------- beta mode (unit)

def test_beta_active_comps_everyone_to_premium():
    users = FakeUsers([_user(plan=ent.PLAN_NONE, tier=ent.TIER_FREE)])
    uc = application.GetEntitlement(users, True, TIER_LIMITS,
                                    beta_active=lambda: True)
    r = uc.execute("u1")
    assert r.tier == ent.TIER_PREMIUM
    assert r.limits == PREMIUM
    # `active` still reflects real subscription state (they're not paying)
    assert r.active is False


def test_beta_toggle_off_reverts_to_real_tier():
    flag = {"on": True}
    users = FakeUsers([_user(plan=ent.PLAN_NONE, tier=ent.TIER_FREE)])
    uc = application.GetEntitlement(users, True, TIER_LIMITS,
                                    beta_active=lambda: flag["on"])
    assert uc.execute("u1").tier == ent.TIER_PREMIUM
    flag["on"] = False
    assert uc.execute("u1").tier == ent.TIER_FREE   # ttl 0 -> re-resolves


def test_override_wins_over_beta_premium():
    users = FakeUsers([_user(plan=ent.PLAN_NONE, score_month_override=5)])
    uc = application.GetEntitlement(users, True, TIER_LIMITS,
                                    beta_active=lambda: True)
    r = uc.execute("u1")
    assert r.tier == ent.TIER_PREMIUM
    assert r.limits["score_month"] == 5    # explicit admin number still wins


def test_invalidate_all_clears_whole_cache():
    users = CountingUsers([_user(plan=ent.PLAN_ACTIVE, tier=ent.TIER_PREMIUM)])
    uc = application.GetEntitlement(users, True, TIER_LIMITS, cache_ttl_seconds=900)
    uc.execute("u1"); uc.execute("u1")
    assert users.reads == 1
    uc.invalidate_all()
    uc.execute("u1")
    assert users.reads == 2


# --------------------------------------------- quota use cases read cmd.limit

class FakeUsage:
    """limit<=0 always denies — mirrors a real UsageRepo.bump_usage on a fresh
    (count=0) row: 0 < limit is the only way through."""

    def bump_usage(self, user_id, kind, limit):
        return limit > 0

    def bump_usage_monthly(self, user_id, kind, limit):
        return limit > 0


class ExplodingAssistLLM:
    def improve_criteria(self, criteria, user_id):
        raise AssertionError("quota should have short-circuited before the LLM call")


def test_improve_criteria_limit_zero_returns_quota_without_calling_llm():
    uc = application.ImproveCriteria(FakeUsage(), ExplodingAssistLLM())
    result = uc.execute(application.ImproveCriteriaCommand(
        user_id="u1", criteria="some rough notes about the job search", limit=0))
    assert result.ok is False
    assert result.reason == "quota"


class FakeConverter:
    def extract_text(self, filename, data):
        raise AssertionError("quota should have short-circuited before conversion")


def test_import_resume_limit_zero_returns_quota():
    uc = application.ImportResume(profiles=None, usage=FakeUsage(), converter=FakeConverter())
    result = uc.execute(application.ImportResumeCommand(
        user_id="u1", filename="resume.pdf", data=b"x", limit=0))
    assert result.ok is False
    assert result.reason == "quota"


# ------------------------------------------- RunPollCycle polls everyone now

class _FakeProfile:
    def __init__(self, user_id):
        self.user_id = user_id
        self.last_poll_at = None   # never polled -> always "due"

    def searches(self):
        return []


class _FakeProfiles:
    def __init__(self, profiles):
        self._profiles = profiles

    def list_pollable_profiles(self, include_skipped=False):
        return list(self._profiles)


class _FakePollState:
    def __init__(self):
        self.cycle_state = {}
        self.user_status = {}

    def get_cycle_state(self):
        return dict(self.cycle_state)

    def set_cycle_state(self, state):
        self.cycle_state = dict(state)

    def set_user_status(self, user_id, status):
        self.user_status[user_id] = dict(status)

    def load_all_user_status(self):
        return {k: dict(v) for k, v in self.user_status.items()}

    def reset_all_user_status(self):
        self.user_status = {}


class _RecordingPollUser:
    def __init__(self):
        self.executed = []

    def execute(self, prof, honor_skip=True, fresh_status=False):
        self.executed.append(prof.user_id)


def test_run_poll_cycle_polls_every_pollable_user():
    """Free is a usable tier now, so RunPollCycle no longer skips anyone by
    entitlement — the per-user monthly evaluation cap (in PollUser) does the
    throttling instead."""
    from jobwatch.application.run_poll_cycle import RunPollCycle

    profiles = _FakeProfiles([_FakeProfile("u1"), _FakeProfile("u2")])
    poll_user = _RecordingPollUser()
    cycle = RunPollCycle(profiles, _FakePollState(), poll_user, poll_concurrency=2)
    cycle.execute()
    assert sorted(poll_user.executed) == ["u1", "u2"]


# --------------------------------------------------------------- route gating

# Premium-only surfaces: a Free (plan=none) user gets 402 "upgrade to Premium".
# The interview→draft (onboarding) endpoints are NOT here — they're all-tiers.
PREMIUM_ONLY_ENDPOINTS_402 = [
    ("post", "/tailor/some-job-id", None),
    ("post", "/cover/some-job-id", None),
    ("post", "/api/criteria/improve", {"json": {"criteria": "x" * 25}}),
    ("post", "/api/resume/improve", {"json": {"markdown": "x" * 105}}),
]


@pytest.mark.parametrize("method,path,kwargs", PREMIUM_ONLY_ENDPOINTS_402)
def test_free_user_gets_402_on_premium_only_endpoints(
        auth_client, billing_on, method, path, kwargs):
    client, user, _password = auth_client
    resp = getattr(client, method)(path, **(kwargs or {}))
    assert resp.status_code == 402, resp.text
    assert resp.json() == {"error": "upgrade to Premium"}


def test_premium_user_not_gated_on_premium_endpoint(auth_client, billing_on):
    client, user, _password = auth_client
    wiring.users.set_plan(user["id"], ent.PLAN_ACTIVE, None, None)
    wiring.users.set_tier(user["id"], ent.TIER_PREMIUM)
    # improve_criteria now passes the feature gate; it may still fail later on
    # the (stubbed-absent) LLM, but it must NOT 402.
    resp = client.post("/api/criteria/improve", json={"criteria": "x" * 25})
    assert resp.status_code != 402, resp.text


@pytest.mark.parametrize("path,answers", [
    ("/api/criteria/interview", {"role": "backend engineer", "location": "remote"}),
    ("/api/searches/interview", {"role": "backend engineer", "location": "remote"}),
])
def test_free_user_can_use_onboarding_interview(auth_client, billing_on, path, answers):
    """The interview→draft paths (criteria + searches) are onboarding — all
    tiers, never the 402 upgrade wall (may 502 on the stubbed-absent LLM)."""
    client, user, _password = auth_client
    resp = client.post(path, json={"answers": answers})
    assert resp.status_code != 402, resp.text


def test_free_user_can_save_profile(auth_client, billing_on):
    """Configuring searches is core to Free — the profile PUT is not gated."""
    client, user, _password = auth_client
    resp = client.put("/api/profile", json={
        "notify_threshold": 70, "criteria": "backend engineer",
        "effort_prompt": "estimate workload", "tailor_resume": False,
        "active": True, "searches": []})
    assert resp.status_code == 200
    assert resp.text == "saved"


def test_free_user_can_save_resume(auth_client, billing_on):
    client, user, _password = auth_client
    resp = client.put("/api/resume", content=b"# resume")
    assert resp.status_code == 200


def _profile_payload(n_searches, score_with_resume=False):
    return {
        "notify_threshold": 70, "criteria": "backend engineer",
        "effort_prompt": "estimate workload", "tailor_resume": False,
        "score_with_resume": score_with_resume, "active": True,
        "searches": [{"search_term": f"role {i}", "location": "Remote",
                      "is_remote": True, "results_wanted": 20, "hours_old": 72}
                     for i in range(n_searches)]}


def test_free_user_search_count_capped(auth_client, billing_on):
    client, user, _password = auth_client
    assert client.put("/api/profile", json=_profile_payload(1)).status_code == 200
    # Free allows 1 saved search; a 2nd → 402 upgrade.
    resp = client.put("/api/profile", json=_profile_payload(2))
    assert resp.status_code == 402
    assert "upgrade" in resp.json()["error"].lower()


def test_basic_user_gets_five_searches(auth_client, billing_on):
    client, user, _password = auth_client
    wiring.users.set_plan(user["id"], ent.PLAN_ACTIVE, None, None)
    wiring.users.set_tier(user["id"], ent.TIER_BASIC)
    assert client.put("/api/profile", json=_profile_payload(5)).status_code == 200
    assert client.put("/api/profile", json=_profile_payload(6)).status_code == 402


def test_free_user_score_with_resume_pinned_off(auth_client, billing_on):
    client, user, _password = auth_client
    resp = client.put("/api/profile", json=_profile_payload(1, score_with_resume=True))
    assert resp.status_code == 200
    # Free can't score with resume — the flag is forced off on save.
    prof = wiring.profiles.get_profile(user["id"])
    assert not prof.score_with_resume


def test_basic_user_can_enable_score_with_resume(auth_client, billing_on):
    client, user, _password = auth_client
    wiring.users.set_plan(user["id"], ent.PLAN_ACTIVE, None, None)
    wiring.users.set_tier(user["id"], ent.TIER_BASIC)
    resp = client.put("/api/profile", json=_profile_payload(1, score_with_resume=True))
    assert resp.status_code == 200
    prof = wiring.profiles.get_profile(user["id"])
    assert prof.score_with_resume


def test_billing_checkout_stays_open_for_free_user(
        auth_client, billing_on, monkeypatch):
    client, user, _password = auth_client

    class FakeBilling:
        def checkout_url(self, user_id, email, customer_id, tier, with_trial=True):
            return "https://stripe.test/checkout/cs_x"

    monkeypatch.setattr(wiring, "start_checkout",
                        application.StartCheckout(wiring.users, FakeBilling(), True))
    resp = client.post("/billing/checkout", json={"tier": "premium"})
    assert resp.status_code == 200
    assert resp.json()["url"] == "https://stripe.test/checkout/cs_x"


def test_dashboard_free_user_200_no_lockout(auth_client, billing_on):
    client, user, _password = auth_client
    resp = client.get("/")
    assert resp.status_code == 200
    # Free is usable — no "payment failed" lockout nudge for a plain none user.
    assert "Payment failed" not in resp.text


def test_dashboard_free_user_near_eval_cap_shows_upsell(auth_client, billing_on):
    client, user, _password = auth_client
    # Burn >=80% of the Free monthly eval cap.
    need = int(0.8 * config.FREE_SCORE_MONTHLY) + 1
    for _ in range(need):
        wiring.usage.bump_usage_monthly(user["id"], "score", 10_000_000)
    resp = client.get("/")
    assert resp.status_code == 200
    assert "See plans" in resp.text
    assert "evaluations this month" in resp.text


def test_dashboard_premium_user_no_upsell(auth_client, billing_on):
    client, user, _password = auth_client
    wiring.users.set_plan(user["id"], ent.PLAN_ACTIVE, None, None)
    wiring.users.set_tier(user["id"], ent.TIER_PREMIUM)
    # Premium never gets the eval-cap upsell (the banner short-circuits on tier).
    resp = client.get("/")
    assert resp.status_code == 200
    assert "See plans" not in resp.text


def test_dashboard_past_due_shows_payment_nudge(auth_client, billing_on):
    client, user, _password = auth_client
    wiring.users.set_plan(user["id"], ent.PLAN_PAST_DUE, None, None)
    resp = client.get("/")
    assert resp.status_code == 200
    assert "Payment failed" in resp.text


def test_settings_stays_200_shows_tier(auth_client, billing_on):
    client, user, _password = auth_client
    resp = client.get("/settings")
    assert resp.status_code == 200
    assert "Billing" in resp.text
    assert "Free" in resp.text   # current tier label for a plan=none user


# The onboarding wizard now always carries an (inert, hidden) upgrade-gate
# modal in its shared assist JS, so "/pricing"/"See plans" appear in the page
# source regardless of tier. The tier-dependent chrome is the subscribe banner
# — assert on its copy, not those generic substrings.
_WELCOME_BANNER = "Upgrade to Premium to unlock resume"


def test_welcome_shows_upgrade_banner_for_free_user(auth_client, billing_on):
    client, user, _password = auth_client
    resp = client.get("/welcome")
    assert resp.status_code == 200
    assert _WELCOME_BANNER in resp.text


def test_welcome_hides_upgrade_banner_for_premium(auth_client, billing_on):
    client, user, _password = auth_client
    wiring.users.set_plan(user["id"], ent.PLAN_ACTIVE, None, None)
    wiring.users.set_tier(user["id"], ent.TIER_PREMIUM)
    resp = client.get("/welcome")
    assert resp.status_code == 200
    assert _WELCOME_BANNER not in resp.text
