"""Pure entitlement policy: given a user's plan + tier (and admin flag),
decide their *effective tier* and which quota limits apply.

This module reads no environment variables and imports nothing beyond
stdlib — it is pure policy, not plumbing. Callers (application use cases /
presentation gating) look up a user's `plan`/`tier`/`is_admin` via UserRepo
and the concrete per-tier limit dicts via container.config, then call
`entitlement_for`.

Two dimensions:
  * `plan`  — the Stripe subscription lifecycle state (none/trialing/active/
              past_due/canceled/comped). Whether a paid subscription is in
              good standing right now.
  * `tier`  — which paid product the subscription is for (basic/premium), or
              free when there's no paid subscription.

Free is the *floor*: every user always gets at least the free tier's limits,
so a canceled or past_due Premium user drops back to Free (still usable, just
the free monthly evaluation cap) rather than to zero. The effective tier is:
  * admin or plan==comped                -> premium
  * plan in {trialing, active}           -> the stored tier (basic/premium),
                                            falling back to free
  * everything else (none/past_due/...)  -> free

Trial-expiry timing is NOT this module's job: Stripe is the source of truth
for subscription state, and its webhooks flip a user's `plan`/`tier` columns
when a trial or subscription actually lapses. This module never looks at a
clock — it just maps whatever plan/tier is currently stored to an Entitlement.
"""
from dataclasses import dataclass

# Every plan value the `users.plan` column can hold.
PLAN_NONE = "none"          # never subscribed
PLAN_TRIALING = "trialing"  # in the Stripe trial period
PLAN_ACTIVE = "active"      # paying, subscription in good standing
PLAN_PAST_DUE = "past_due"  # payment failed, grace period
PLAN_CANCELED = "canceled"  # subscription ended
PLAN_COMPED = "comped"      # admin-granted free access

# Every tier value the `users.tier` column can hold.
TIER_FREE = "free"        # no paid subscription — the usable floor
TIER_BASIC = "basic"      # $3/mo — more evaluations, no premium extras
TIER_PREMIUM = "premium"  # $9/mo — full feature set (tailoring, etc.)

# Tier ladder, low -> high. Used to tell an upgrade (apply immediately, with
# proration) from a downgrade (defer to the next billing cycle) when a
# subscriber switches plans — see application/change_plan.py.
TIER_RANK = {TIER_FREE: 0, TIER_BASIC: 1, TIER_PREMIUM: 2}

# Plans whose stored paid tier is in good standing (so it actually applies).
_GOOD_STANDING = frozenset({PLAN_TRIALING, PLAN_ACTIVE})
# Paid tiers (a stored tier only counts when it's one of these).
_PAID_TIERS = frozenset({TIER_BASIC, TIER_PREMIUM})


def effective_tier(plan: str, tier: str, is_admin: bool) -> str:
    """The tier whose limits actually apply right now (see module docstring).
    Free is the floor: anything not in good standing resolves to free."""
    if is_admin or plan == PLAN_COMPED:
        return TIER_PREMIUM
    if plan in _GOOD_STANDING and tier in _PAID_TIERS:
        return tier
    return TIER_FREE


@dataclass
class Entitlement:
    """The outcome of evaluating a user's plan/tier: whether they're on a
    paid (or comped/admin) plan, the plan lifecycle state, the effective
    tier, and the quota-limit dict for that tier (the caller's own per-tier
    constants — see entitlement_for)."""
    active: bool
    plan: str
    tier: str
    limits: dict[str, int]


def entitlement_for(plan: str, tier: str, is_admin: bool,
                    tier_limits: dict[str, dict[str, int]]) -> Entitlement:
    """Resolve the effective tier and pick its limits dict.

    `active` means "on a paid/comped plan" — used for UI copy ("you're
    subscribed"), NOT for whether the app is usable: Free is always usable.
    `tier_limits` maps each tier name (free/basic/premium) to its limit dict.
    """
    eff = effective_tier(plan, tier, is_admin)
    active = eff in _PAID_TIERS
    return Entitlement(active=active, plan=plan, tier=eff,
                       limits=tier_limits[eff])
