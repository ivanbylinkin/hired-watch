"""Stripe billing gateway — implements domain.gateways.BillingGateway
against the real `stripe` package.

Every call passes `api_key=` explicitly rather than mutating the process-
global `stripe.api_key`, so constructing this adapter has no import-time or
construction-time side effect and tests can monkeypatch the `stripe.*`
resource classes directly without needing a live key.

Webhook events come back as `stripe.Event` (a `StripeObject`, not a plain
dict) from `stripe.Webhook.construct_event` — `.to_dict()` converts it
(recursively) to the plain `dict` the BillingGateway Protocol promises, so
callers (HandleStripeEvent) never import `stripe` themselves.
"""
import logging

import stripe

from ..container import config
from ..domain.errors import InvalidInput

log = logging.getLogger("jobwatch.infrastructure.stripe_billing")


class StripeBillingGateway:
    """Implements domain.gateways.BillingGateway against the Stripe API."""

    def __init__(self, secret_key: str = "", webhook_secret: str = "",
                prices: dict[str, str] | None = None, trial_days: int = 7,
                app_base_url: str = ""):
        self._api_key = secret_key or config.STRIPE_SECRET_KEY
        self._webhook_secret = webhook_secret or config.STRIPE_WEBHOOK_SECRET
        # tier name -> Stripe price id (basic/premium). None -> read config.
        self._prices = prices if prices is not None else config.STRIPE_TIER_PRICES
        self._trial_days = trial_days or config.TRIAL_DAYS
        self._base = app_base_url or config.APP_BASE_URL

    def checkout_url(self, user_id: str, email: str,
                     customer_id: str | None, tier: str,
                     with_trial: bool = True) -> str:
        price_id = self._prices.get(tier)
        if not price_id:
            raise InvalidInput(f"no Stripe price configured for tier {tier!r}")
        kwargs = dict(
            mode="subscription",
            line_items=[{"price": price_id, "quantity": 1}],
            client_reference_id=user_id,
            success_url=f"{self._base}/settings?upgraded=1#billing",
            cancel_url=f"{self._base}/settings#billing",
            api_key=self._api_key,
        )
        # Only first-time subscribers get the free trial; a re-subscribe after
        # a canceled/downgraded trial passes with_trial=False (StartCheckout),
        # so no subscription_data.trial_period_days at all.
        if with_trial:
            kwargs["subscription_data"] = {"trial_period_days": self._trial_days}
        if customer_id:
            kwargs["customer"] = customer_id
        else:
            kwargs["customer_email"] = email
        session = stripe.checkout.Session.create(**kwargs)
        return session.url

    def change_subscription_tier(self, subscription_id: str,
                                 new_price_id: str) -> None:
        # Swap the subscription's single line item to the new price, prorating
        # the difference. Fetch the current item id first — Subscription.modify
        # needs {id, price} to replace (rather than add) the item.
        sub = stripe.Subscription.retrieve(subscription_id, api_key=self._api_key)
        item_id = sub["items"]["data"][0]["id"]
        stripe.Subscription.modify(
            subscription_id,
            items=[{"id": item_id, "price": new_price_id}],
            proration_behavior="create_prorations",
            api_key=self._api_key)

    def schedule_tier_change(self, subscription_id: str,
                             new_price_id: str) -> None:
        # Defer a downgrade to the next billing cycle via a subscription
        # schedule: phase 1 keeps the current price through the current period,
        # phase 2 switches to new_price_id when phase 1 ends (= period end), no
        # proration. `end_behavior=release` hands control back to a plain
        # subscription once phase 2 starts. When phase 2 activates Stripe fires
        # customer.subscription.updated with the new price -> HandleStripeEvent
        # re-syncs the tier.
        sub = stripe.Subscription.retrieve(subscription_id, api_key=self._api_key)
        item = sub["items"]["data"][0]
        sched = stripe.SubscriptionSchedule.create(
            from_subscription=subscription_id, api_key=self._api_key)
        cur = sched["phases"][0]
        stripe.SubscriptionSchedule.modify(
            sched["id"], end_behavior="release", proration_behavior="none",
            phases=[
                {"items": [{"price": item["price"]["id"], "quantity": 1}],
                 "start_date": cur["start_date"], "end_date": cur["end_date"]},
                {"items": [{"price": new_price_id, "quantity": 1}]},
            ], api_key=self._api_key)

    def clear_pending_change(self, subscription_id: str) -> None:
        # Undo a scheduled change before it lands. Covers both deferral shapes:
        # a downgrade schedule (release it -> the subscription keeps its current
        # price) and a pending cancel (cancel_at_period_end -> un-cancel).
        # Idempotent: a no-op when neither is set. Subscription.retrieve returns
        # a StripeObject (no dict .get); .to_dict() gives the plain dict.
        sub = stripe.Subscription.retrieve(
            subscription_id, api_key=self._api_key).to_dict()
        if sub.get("schedule"):
            stripe.SubscriptionSchedule.release(
                sub["schedule"], api_key=self._api_key)
        if sub.get("cancel_at_period_end"):
            stripe.Subscription.modify(
                subscription_id, cancel_at_period_end=False,
                api_key=self._api_key)

    def parse_event(self, payload: bytes, sig_header: str) -> dict:
        try:
            event = stripe.Webhook.construct_event(
                payload, sig_header, self._webhook_secret)
        except stripe.SignatureVerificationError as exc:
            raise InvalidInput(f"bad stripe webhook signature: {exc}") from exc
        return event.to_dict()

    def cancel_subscription(self, subscription_id: str,
                            at_period_end: bool = True) -> None:
        if at_period_end:
            stripe.Subscription.modify(
                subscription_id, cancel_at_period_end=True,
                api_key=self._api_key)
        else:
            stripe.Subscription.cancel(subscription_id, api_key=self._api_key)

    def delete_customer(self, customer_id: str) -> None:
        stripe.Customer.delete(customer_id, api_key=self._api_key)
