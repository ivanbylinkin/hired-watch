"""Cancel a subscription from our own site (the "cancel / downgrade to Free"
action) — Stripe cancels at period end, so the user keeps paid access until
the paid period they've already paid for runs out, then the
customer.subscription.deleted webhook drops them to the free tier floor.

billing_enabled is injected via the ctor (application stays config-free).
"""
from ..domain.entitlements import TIER_FREE
from ..domain.gateways import BillingGateway
from ..domain.repositories import UserRepo
from ._dto import CancelPlanCommand, CancelPlanResult


class CancelPlan:
    def __init__(self, users: UserRepo, billing: BillingGateway,
                 billing_enabled: bool):
        self._users = users
        self._billing = billing
        self._billing_enabled = billing_enabled

    def execute(self, cmd: CancelPlanCommand) -> CancelPlanResult:
        if not self._billing_enabled:
            return CancelPlanResult(ok=False, reason="billing_disabled")
        user = self._users.get_user(cmd.user_id)
        if not user:
            return CancelPlanResult(ok=False, reason="user_not_found")
        if not user.stripe_subscription_id:
            return CancelPlanResult(ok=False, reason="no_subscription")
        self._billing.cancel_subscription(
            user.stripe_subscription_id, at_period_end=True)
        # A cancel is a deferred downgrade to Free; record it so the Billing
        # tab shows the pending "-> Free" change (with a revert affordance),
        # cleared when customer.subscription.deleted lands at period end.
        self._users.set_pending_tier(cmd.user_id, TIER_FREE)
        return CancelPlanResult(ok=True)
