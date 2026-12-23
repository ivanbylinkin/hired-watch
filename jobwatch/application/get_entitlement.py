"""Resolve a user's entitlement: their effective tier (free/basic/premium)
and the quota-limit dict that applies.

billing_enabled is injected via the constructor (from container.config.
BILLING_ENABLED), same pattern as StartCheckout — application stays
config-free, and tests can flip the flag without touching os.environ. When
billing is off (household deployments, and the existing test suite — no
STRIPE_SECRET_KEY configured), every user is comped onto the Premium tier:
full limits, no gating. When billing is on, the decision defers entirely to
the pure domain.entitlements.entitlement_for policy, keyed off the user's
stored plan/tier/is_admin.

tier_limits is a plain dict built by wiring from container.config (see
wiring.py's entitlements section) mapping each tier name (free/basic/premium)
to its limit dict with keys "tailor", "cover", "upload", "assist", "score",
"score_month". Free is the floor — even a lapsed or never-subscribed user
gets the free tier's limits (30 evaluations/month), never zero.

Caching (cache_ttl_seconds > 0): billing-on, the poll cycle's due-gate resolves
every pollable user's entitlement on every wake (RunPollCycle._is_due ->
poll_bounds -> here), which is a users-table read per user per wake. A short
per-user TTL cache collapses that to one read per user per TTL. Correctness is
kept by explicit invalidate(user_id) on the only writes that change an
entitlement — plan/tier (CompUser, HandleStripeEvent); is_active is NOT an
input, so account enable/disable needs no invalidation. The TTL is only a
backstop for any missed invalidation, not the primary freshness mechanism.
ttl=0 (the default) disables caching entirely, so test-constructed instances
and the billing-off path behave exactly as before.
"""
import threading
import time
from collections.abc import Callable

from ..domain import entitlements as ent
from ..domain.entitlements import Entitlement
from ..domain.repositories import UserRepo


class GetEntitlement:
    def __init__(self, users: UserRepo, billing_enabled: bool,
                tier_limits: dict[str, dict[str, int]],
                cache_ttl_seconds: float = 0,
                beta_active: Callable[[], bool] | None = None):
        self._users = users
        self._billing_enabled = billing_enabled
        self._tier_limits = tier_limits
        self._ttl = cache_ttl_seconds
        # While beta is on, every user is comped onto Premium regardless of
        # their stored plan/tier (which is left untouched, so they revert
        # automatically when beta ends). A callable, read live per resolve, so
        # an admin toggle takes effect on the next resolve (and invalidate_all
        # drops any cached copies at once). None = no beta gate.
        self._beta_active = beta_active
        # user_id -> (expiry_monotonic, Entitlement). Guarded because the poll
        # cycle resolves entitlements from a ThreadPoolExecutor.
        self._cache: dict[str, tuple[float, Entitlement]] = {}
        self._lock = threading.Lock()

    def execute(self, user_id: str) -> Entitlement:
        if not self._billing_enabled:
            # No per-user state -> nothing to cache or invalidate.
            return Entitlement(active=True, plan=ent.PLAN_COMPED,
                               tier=ent.TIER_PREMIUM,
                               limits=self._tier_limits[ent.TIER_PREMIUM])
        if self._ttl > 0:
            now = time.monotonic()
            with self._lock:
                hit = self._cache.get(user_id)
                if hit is not None and hit[0] > now:
                    return hit[1]
        result = self._resolve(user_id)
        if self._ttl > 0:
            with self._lock:
                self._cache[user_id] = (time.monotonic() + self._ttl, result)
        return result

    def _resolve(self, user_id: str) -> Entitlement:
        user = self._users.get_user(user_id)
        if not user:
            # Defense in depth: callers only ever pass a user_id already
            # resolved from a live session/action token, so this isn't a real
            # path — but a missing row reads as the free floor, not a crash.
            return Entitlement(active=False, plan=ent.PLAN_NONE,
                               tier=ent.TIER_FREE,
                               limits=self._tier_limits[ent.TIER_FREE])
        result = ent.entitlement_for(user.plan, user.tier or ent.TIER_FREE,
                                     bool(user.is_admin), self._tier_limits)
        # Beta: comp everyone onto Premium (limits + effective tier) without
        # touching stored plan/tier, so they fall back automatically when beta
        # ends. `active` stays as-is (it means "on a paid/comped plan" for UI
        # copy — a beta Free user isn't actually subscribed).
        if self._beta_active is not None and self._beta_active():
            result = Entitlement(active=result.active, plan=result.plan,
                                 tier=ent.TIER_PREMIUM,
                                 limits=self._tier_limits[ent.TIER_PREMIUM])
        # Admin per-user override of the monthly evaluate cap, applied last so
        # an explicit number wins over both the tier and the beta Premium
        # limits. Copy the limits dict — never mutate the shared tier_limits.
        if user.score_month_override is not None:
            result = Entitlement(
                active=result.active, plan=result.plan, tier=result.tier,
                limits={**result.limits,
                        "score_month": user.score_month_override})
        return result

    def invalidate(self, user_id: str) -> None:
        """Drop a user's cached entitlement — call after any plan/tier write so
        the change is visible on the next resolve rather than after the TTL."""
        if self._ttl <= 0:
            return
        with self._lock:
            self._cache.pop(user_id, None)

    def invalidate_all(self) -> None:
        """Drop every cached entitlement — call after a change that affects
        all users at once (e.g. toggling beta mode) so it's visible on the
        next resolve rather than after each entry's TTL."""
        if self._ttl <= 0:
            return
        with self._lock:
            self._cache.clear()
