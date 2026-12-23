"""Undo a not-yet-applied deferred plan change (a scheduled downgrade or a
pending cancel) — the "Keep current plan" action on the Billing tab.

Releases the Stripe subscription schedule / un-cancels at the gateway
(BillingGateway.clear_pending_change), then clears the local pending_tier
mirror. The effective tier never moved (the change hadn't landed), so there's
nothing for the webhook to re-sync here.

billing_enabled is injected via the ctor (application stays config-free).
"""
from ..domain.gateways import BillingGateway
from ..domain.repositories import UserRepo
from ._dto import RevertChangeCommand, RevertChangeResult


class RevertChange:
    def __init__(self, users: UserRepo, billing: BillingGateway,
                 billing_enabled: bool):
        self._users = users
        self._billing = billing
        self._billing_enabled = billing_enabled

    def execute(self, cmd: RevertChangeCommand) -> RevertChangeResult:
        if not self._billing_enabled:
            return RevertChangeResult(ok=False, reason="billing_disabled")
        user = self._users.get_user(cmd.user_id)
        if not user:
            return RevertChangeResult(ok=False, reason="user_not_found")
        if not user.stripe_subscription_id:
            return RevertChangeResult(ok=False, reason="no_subscription")
        self._billing.clear_pending_change(user.stripe_subscription_id)
        self._users.set_pending_tier(cmd.user_id, None)
        return RevertChangeResult(ok=True)
