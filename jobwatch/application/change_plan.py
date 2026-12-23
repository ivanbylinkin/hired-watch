"""Switch a subscribed user between paid tiers on our own site — Stripe
handles the payment method, we drive the plan change via the API, no
Stripe-hosted portal.

Upgrades apply immediately (prorated) via change_subscription_tier;
downgrades are deferred to the next billing cycle via schedule_tier_change,
so the user keeps their current tier and price until renewal. The one thing
written locally is pending_tier (a display mirror of the deferred switch) —
the effective tier is still re-synced from the customer.subscription.updated
webhook (HandleStripeEvent), Stripe being the single source of truth.

billing_enabled + tier_prices (tier name -> Stripe price id) are injected via
the ctor (application stays config-free), so every reason is reachable in a
plain unit test without touching os.environ.
"""
from ..domain.entitlements import TIER_BASIC, TIER_PREMIUM, TIER_RANK
from ..domain.gateways import BillingGateway
from ..domain.repositories import UserRepo
from ._dto import ChangePlanCommand, ChangePlanResult

_PAID_TIERS = (TIER_BASIC, TIER_PREMIUM)


class ChangePlan:
    def __init__(self, users: UserRepo, billing: BillingGateway,
                 billing_enabled: bool, tier_prices: dict[str, str]):
        self._users = users
        self._billing = billing
        self._billing_enabled = billing_enabled
        self._tier_prices = tier_prices

    def execute(self, cmd: ChangePlanCommand) -> ChangePlanResult:
        if not self._billing_enabled:
            return ChangePlanResult(ok=False, reason="billing_disabled")
        price_id = self._tier_prices.get(cmd.tier) if cmd.tier in _PAID_TIERS else None
        if not price_id:
            return ChangePlanResult(ok=False, reason="invalid_tier")
        user = self._users.get_user(cmd.user_id)
        if not user:
            return ChangePlanResult(ok=False, reason="user_not_found")
        if not user.stripe_subscription_id:
            # No live subscription to modify — the caller should route them
            # through Checkout instead (StartCheckout), not this.
            return ChangePlanResult(ok=False, reason="no_subscription")
        sub_id = user.stripe_subscription_id
        # Upgrade vs downgrade off the ladder (free<basic<premium), using the
        # stored paid tier as "current". Reselecting the current tier just
        # cancels any pending change (a revert).
        current_rank = TIER_RANK.get(user.tier, 0)
        target_rank = TIER_RANK.get(cmd.tier, 0)
        if target_rank == current_rank:
            self._billing.clear_pending_change(sub_id)
            self._users.set_pending_tier(cmd.user_id, None)
            return ChangePlanResult(ok=True)
        if target_rank > current_rank:
            # Upgrade — apply now, prorated. Drop any pending downgrade first
            # so the immediate change isn't fighting a live schedule.
            if user.pending_tier:
                self._billing.clear_pending_change(sub_id)
                self._users.set_pending_tier(cmd.user_id, None)
            self._billing.change_subscription_tier(sub_id, price_id)
            return ChangePlanResult(ok=True)
        # Downgrade — defer to the next billing cycle.
        self._billing.schedule_tier_change(sub_id, price_id)
        self._users.set_pending_tier(cmd.user_id, cmd.tier)
        return ChangePlanResult(ok=True, deferred=True)
