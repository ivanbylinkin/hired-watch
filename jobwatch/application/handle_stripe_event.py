"""Dispatch a signature-verified Stripe webhook event to the right plan-sync
side effect.

Every branch returns Result(ok=True) — including duplicates, ignored event
types, and events referencing a user this app can't find — because a
non-200 response makes Stripe retry the delivery forever; "couldn't apply
this event" is a log line (and, at the route layer, a Sentry breadcrumb for
truly unexpected exceptions), never a failed webhook response.

Status -> plan mapping (Stripe subscription.status -> users.plan):
    trialing            -> trialing
    active              -> active
    past_due            -> past_due
    canceled            -> canceled
    unpaid              -> canceled
    incomplete_expired  -> canceled
    incomplete          -> none
    paused              -> past_due
    (anything else)     -> none

checkout.session.completed only *optimistically* sets plan=trialing and
links the Stripe ids — it deliberately does not fetch the subscription to
learn its real status (the task's "fetch not required" simplification).
Stripe always follows a completed checkout with a customer.subscription.
created/updated event carrying the authoritative status + trial/period
dates, which _sync_subscription then applies.
"""
import datetime
import logging

from ..domain import entitlements as ent
from ..domain.repositories import StripeEventRepo, UserRepo
from ._dto import HandleStripeEventCommand, HandleStripeEventResult

log = logging.getLogger("jobwatch.application.handle_stripe_event")

_STATUS_TO_PLAN = {
    "trialing": ent.PLAN_TRIALING,
    "active": ent.PLAN_ACTIVE,
    "past_due": ent.PLAN_PAST_DUE,
    "canceled": ent.PLAN_CANCELED,
    "unpaid": ent.PLAN_CANCELED,
    "incomplete_expired": ent.PLAN_CANCELED,
    "incomplete": ent.PLAN_NONE,
    "paused": ent.PLAN_PAST_DUE,
}


def _unix_to_iso(ts) -> str | None:
    """Unix seconds -> the same 'YYYY-MM-DD HH:MM:SS' (UTC, no offset) shape
    sqlite's datetime('now') produces for every other timestamp column, so
    trial_ends_at/current_period_end sort/compare consistently with
    created_at etc."""
    if ts is None:
        return None
    return datetime.datetime.fromtimestamp(
        int(ts), tz=datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _period_end(sub: dict):
    """current_period_end moved off the top-level Subscription object onto
    each SubscriptionItem in newer Stripe API versions — try the classic
    top-level field first, then the first subscription item, so this keeps
    working across API versions without pinning one."""
    top = sub.get("current_period_end")
    if top is not None:
        return top
    items = (sub.get("items") or {}).get("data") or []
    if items:
        return items[0].get("current_period_end")
    return None


def _sub_price_id(sub: dict) -> str | None:
    """The price id on the subscription's (single) line item, used to derive
    the paid tier. None if the item/price shape isn't present."""
    items = (sub.get("items") or {}).get("data") or []
    if not items:
        return None
    price = items[0].get("price") or {}
    return price.get("id")


class HandleStripeEvent:
    def __init__(self, users: UserRepo, events: StripeEventRepo,
                 price_to_tier: dict[str, str] | None = None,
                 get_entitlement=None):
        self._users = users
        self._events = events
        # Stripe price id -> tier name (basic/premium). Lets a subscription
        # webhook derive which product the customer is on from the price on
        # its line item. Empty (household/tests) -> tier stays whatever it was.
        self._price_to_tier = price_to_tier or {}
        # Every handler here writes plan/tier -> the user's entitlement changes;
        # drop its cached copy so gating reflects the webhook immediately.
        self._get_entitlement = get_entitlement

    def _invalidate(self, user_id: str) -> None:
        if self._get_entitlement is not None:
            self._get_entitlement.invalidate(user_id)

    def execute(self, cmd: HandleStripeEventCommand) -> HandleStripeEventResult:
        event = cmd.event
        event_id = event.get("id", "")
        if event_id and not self._events.record(event_id):
            return HandleStripeEventResult(ok=True, duplicate=True)

        event_type = event.get("type", "")
        obj = (event.get("data") or {}).get("object") or {}

        if event_type == "checkout.session.completed":
            self._on_checkout_completed(obj)
        elif event_type in ("customer.subscription.updated",
                            "customer.subscription.created"):
            self._sync_subscription(obj)
        elif event_type == "customer.subscription.deleted":
            self._on_subscription_deleted(obj)
        elif event_type == "invoice.payment_failed":
            self._on_payment_failed(obj)
        else:
            return HandleStripeEventResult(ok=True, ignored=True)
        return HandleStripeEventResult(ok=True)

    # ---------------------------------------------------------- handlers

    def _on_checkout_completed(self, session: dict) -> None:
        user_id = session.get("client_reference_id")
        customer_id = session.get("customer")
        subscription_id = session.get("subscription")
        if not user_id:
            log.warning("checkout.session.completed with no client_reference_id "
                       "(session %s)", session.get("id"))
            return
        user = self._users.get_user(user_id)
        if not user:
            # We set client_reference_id ourselves, so an unresolvable one is a
            # real reconciliation bug (money in, no account to credit) — never a
            # Stripe event-ordering race. Error → Sentry event.
            log.error("checkout.session.completed for unknown user_id=%s", user_id)
            return
        self._users.link_stripe(user_id, customer_id, subscription_id)
        # Optimistic: the real status/dates arrive via the subscription
        # created/updated event Stripe sends immediately after (see module
        # docstring) — don't fetch the subscription just to duplicate that.
        self._users.set_plan(user_id, ent.PLAN_TRIALING, None, None)
        # A completed checkout has consumed this account's one free trial
        # (first-time checkouts carry a trial; a re-subscribe already has the
        # flag set) — mark it so a future re-subscribe omits the trial.
        if not user.trial_used:
            self._users.set_trial_used(user_id)
        self._invalidate(user_id)

    def _sync_subscription(self, sub: dict) -> None:
        customer_id = sub.get("customer")
        user = self._users.get_by_stripe_customer(customer_id) if customer_id else None
        if not user:
            log.warning("subscription event for unknown customer=%s", customer_id)
            return
        plan = _STATUS_TO_PLAN.get(sub.get("status"), ent.PLAN_NONE)
        trial_ends_at = _unix_to_iso(sub.get("trial_end"))
        current_period_end = _unix_to_iso(_period_end(sub))
        self._users.set_plan(user.id, plan, trial_ends_at, current_period_end)
        # A trialing status (or any trial_end — Stripe keeps it set after a
        # trial converts) means this account has used its one free trial; record
        # it so a re-subscribe after cancel/downgrade doesn't mint a second one.
        if not user.trial_used and (plan == ent.PLAN_TRIALING or trial_ends_at):
            self._users.set_trial_used(user.id)
        # Derive the paid tier from the subscription's price. Unknown/missing
        # price -> leave the stored tier untouched (don't clobber it to free
        # on an event whose shape we can't map).
        tier = self._price_to_tier.get(_sub_price_id(sub))
        if tier:
            self._users.set_tier(user.id, tier)
            # A scheduled downgrade just landed (the new price is now live) —
            # clear the pending mirror so the Billing tab stops showing it.
            if user.pending_tier and tier == user.pending_tier:
                self._users.set_pending_tier(user.id, None)
        self._invalidate(user.id)

    def _on_subscription_deleted(self, sub: dict) -> None:
        customer_id = sub.get("customer")
        user = self._users.get_by_stripe_customer(customer_id) if customer_id else None
        if not user:
            log.error("subscription.deleted for unknown customer=%s", customer_id)
            return
        trial_ends_at = _unix_to_iso(sub.get("trial_end"))
        current_period_end = _unix_to_iso(_period_end(sub))
        self._users.set_plan(user.id, ent.PLAN_CANCELED, trial_ends_at,
                             current_period_end)
        # Subscription is gone — drop back to the free tier floor. A pending
        # cancel (-> free) has now landed, so clear its mirror too.
        self._users.set_tier(user.id, ent.TIER_FREE)
        self._users.set_pending_tier(user.id, None)
        self._invalidate(user.id)

    def _on_payment_failed(self, invoice: dict) -> None:
        customer_id = invoice.get("customer")
        user = self._users.get_by_stripe_customer(customer_id) if customer_id else None
        if not user:
            log.error("invoice.payment_failed for unknown customer=%s", customer_id)
            return
        # TODO(billing): send a "payment failed" email once emails.py grows
        # a template for it (later step) — this just flips gating state.
        self._users.set_plan(user.id, ent.PLAN_PAST_DUE, user.trial_ends_at,
                             user.current_period_end)
        self._invalidate(user.id)
