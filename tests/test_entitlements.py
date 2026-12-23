"""Unit tests for the pure entitlement policy (jobwatch/domain/entitlements.py).

No fixtures needed — entitlement_for takes plain values and returns a plain
dataclass, no db/env involved. The policy resolves an *effective tier* from
(plan, stored tier, is_admin) and returns that tier's limit dict; Free is the
floor (usable, never zero) so a lapsed paid plan drops to Free, not nothing.
"""
import pytest

from jobwatch.domain import entitlements as e

FREE = {"tailor": 0, "score": 3000, "score_month": 30}
BASIC = {"tailor": 0, "score": 3000, "score_month": 1500}
PREMIUM = {"tailor": 30, "score": 3000, "score_month": 3000}
TIER_LIMITS = {e.TIER_FREE: FREE, e.TIER_BASIC: BASIC, e.TIER_PREMIUM: PREMIUM}


def _ent(plan, tier, is_admin=False):
    return e.entitlement_for(plan, tier, is_admin, TIER_LIMITS)


# ----------------------------------------------------------- effective tier

@pytest.mark.parametrize("plan", [e.PLAN_TRIALING, e.PLAN_ACTIVE])
def test_good_standing_paid_tier_applies(plan):
    ent = _ent(plan, e.TIER_PREMIUM)
    assert ent.tier == e.TIER_PREMIUM
    assert ent.active is True
    assert ent.limits == PREMIUM


@pytest.mark.parametrize("plan", [e.PLAN_TRIALING, e.PLAN_ACTIVE])
def test_basic_tier_in_good_standing(plan):
    ent = _ent(plan, e.TIER_BASIC)
    assert ent.tier == e.TIER_BASIC
    assert ent.active is True
    assert ent.limits == BASIC


@pytest.mark.parametrize("plan", [e.PLAN_NONE, e.PLAN_PAST_DUE, e.PLAN_CANCELED])
def test_lapsed_or_never_subscribed_drops_to_free_floor(plan):
    # Even a stored premium tier drops to Free when the plan isn't in good
    # standing — Free is usable, not a lockout.
    ent = _ent(plan, e.TIER_PREMIUM)
    assert ent.tier == e.TIER_FREE
    assert ent.active is False
    assert ent.limits == FREE


def test_comped_is_premium():
    ent = _ent(e.PLAN_COMPED, e.TIER_FREE)
    assert ent.tier == e.TIER_PREMIUM
    assert ent.active is True
    assert ent.limits == PREMIUM


@pytest.mark.parametrize("plan", [
    e.PLAN_NONE, e.PLAN_TRIALING, e.PLAN_ACTIVE, e.PLAN_PAST_DUE,
    e.PLAN_CANCELED, e.PLAN_COMPED,
])
def test_admin_is_always_premium_regardless_of_plan(plan):
    ent = _ent(plan, e.TIER_FREE, is_admin=True)
    assert ent.tier == e.TIER_PREMIUM
    assert ent.active is True
    assert ent.limits == PREMIUM


def test_unknown_stored_tier_reads_as_free():
    # A garbage/empty tier string on a good-standing plan falls back to free
    # rather than KeyError-ing.
    ent = _ent(e.PLAN_ACTIVE, "bogus")
    assert ent.tier == e.TIER_FREE
    assert ent.limits == FREE


def test_entitlement_is_a_plain_dataclass_with_expected_fields():
    ent = _ent(e.PLAN_ACTIVE, e.TIER_PREMIUM)
    assert isinstance(ent, e.Entitlement)
    assert (ent.active, ent.plan, ent.tier, ent.limits) == (
        True, "active", e.TIER_PREMIUM, PREMIUM)


def test_effective_tier_helper_matches():
    assert e.effective_tier(e.PLAN_ACTIVE, e.TIER_BASIC, False) == e.TIER_BASIC
    assert e.effective_tier(e.PLAN_CANCELED, e.TIER_PREMIUM, False) == e.TIER_FREE
    assert e.effective_tier(e.PLAN_NONE, e.TIER_FREE, True) == e.TIER_PREMIUM
