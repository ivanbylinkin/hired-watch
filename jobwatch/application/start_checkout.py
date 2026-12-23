"""Start a Stripe Checkout session for a user's subscription.

billing_enabled is injected via the constructor (from container.config.
BILLING_ENABLED) rather than read here — application stays config-free, and
tests can flip the flag without touching os.environ.
"""
from ..domain.entitlements import TIER_BASIC, TIER_PREMIUM
from ..domain.gateways import BillingGateway
from ..domain.repositories import UserRepo
from ._dto import StartCheckoutCommand, StartCheckoutResult

_PAID_TIERS = (TIER_BASIC, TIER_PREMIUM)


class StartCheckout:
    def __init__(self, users: UserRepo, billing: BillingGateway,
                billing_enabled: bool):
        self._users = users
        self._billing = billing
        self._billing_enabled = billing_enabled

    def execute(self, cmd: StartCheckoutCommand) -> StartCheckoutResult:
        if not self._billing_enabled:
            return StartCheckoutResult(ok=False, reason="billing_disabled")
        if cmd.tier not in _PAID_TIERS:
            return StartCheckoutResult(ok=False, reason="invalid_tier")
        user = self._users.get_user(cmd.user_id)
        if not user:
            return StartCheckoutResult(ok=False, reason="user_not_found")
        # A free trial is once per account: a user who already consumed one
        # (canceled/downgraded before or after it converted) re-subscribes
        # without a trial. trial_used is set by the subscription webhook.
        url = self._billing.checkout_url(
            user.id, user.email, user.stripe_customer_id, cmd.tier,
            with_trial=not user.trial_used)
        return StartCheckoutResult(ok=True, url=url)
