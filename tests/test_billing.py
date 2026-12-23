"""Stripe billing core: HandleStripeEvent dispatch/idempotency + tier sync,
StartCheckout/ChangePlan/CancelPlan use cases, and the /billing/* routes.

Unit tests use plain in-memory fakes for UserRepo/StripeEventRepo/
BillingGateway rather than the real sqlite/stripe adapters — these are pure
dispatch-logic tests, no DB or network involved. The route tests and the
end-to-end happy path use the real `client`/`auth_client` fixtures (real
sqlite via fresh_db) and monkeypatch only `wiring.billing_gateway.parse_event`,
since that's the one call that would otherwise need a real Stripe signature.
"""
from jobwatch import application
from jobwatch.domain import entitlements as ent
from jobwatch.domain.entities import User
from jobwatch.domain.errors import InvalidInput
from jobwatch.application.handle_stripe_event import _STATUS_TO_PLAN, HandleStripeEvent
from jobwatch.application.cancel_plan import CancelPlan
from jobwatch.application.change_plan import ChangePlan
from jobwatch.application.revert_change import RevertChange
from jobwatch.application.start_checkout import StartCheckout
from jobwatch.container import wiring
from jobwatch.infrastructure.sqlite import users as users_repo

# Price ids the fakes/events use, and the tier map the handler is built with.
PRICE_BASIC = "price_basic"
PRICE_PREMIUM = "price_premium"
TIER_PRICES = {"basic": PRICE_BASIC, "premium": PRICE_PREMIUM}
PRICE_TO_TIER = {PRICE_BASIC: "basic", PRICE_PREMIUM: "premium"}

# --------------------------------------------------------------- fakes


class FakeUsers:
    """Minimal in-memory stand-in for domain.repositories.UserRepo — only the
    methods HandleStripeEvent/StartCheckout/ChangePlan/CancelPlan call."""

    def __init__(self, users=None):
        self._by_id = {u.id: u for u in (users or [])}

    def get_user(self, user_id):
        return self._by_id.get(user_id)

    def get_by_stripe_customer(self, customer_id):
        for u in self._by_id.values():
            if u.stripe_customer_id == customer_id:
                return u
        return None

    def link_stripe(self, user_id, customer_id, subscription_id):
        u = self._by_id[user_id]
        u.stripe_customer_id = customer_id
        u.stripe_subscription_id = subscription_id

    def set_plan(self, user_id, plan, trial_ends_at, current_period_end):
        u = self._by_id[user_id]
        u.plan = plan
        u.trial_ends_at = trial_ends_at
        u.current_period_end = current_period_end

    def set_tier(self, user_id, tier):
        self._by_id[user_id].tier = tier

    def set_pending_tier(self, user_id, tier):
        self._by_id[user_id].pending_tier = tier

    def set_trial_used(self, user_id):
        self._by_id[user_id].trial_used = 1


class FakeEvents:
    """Minimal in-memory stand-in for domain.repositories.StripeEventRepo."""

    def __init__(self):
        self._seen = set()

    def record(self, event_id):
        if event_id in self._seen:
            return False
        self._seen.add(event_id)
        return True


class FakeBilling:
    """Minimal in-memory stand-in for domain.gateways.BillingGateway."""

    def __init__(self):
        self.checkout_calls = []
        self.change_calls = []
        self.schedule_calls = []
        self.clear_calls = []
        self.cancel_calls = []

    def checkout_url(self, user_id, email, customer_id, tier, with_trial=True):
        self.checkout_calls.append((user_id, email, customer_id, tier, with_trial))
        return "https://stripe.test/checkout/cs_123"

    def change_subscription_tier(self, subscription_id, new_price_id):
        self.change_calls.append((subscription_id, new_price_id))

    def schedule_tier_change(self, subscription_id, new_price_id):
        self.schedule_calls.append((subscription_id, new_price_id))

    def clear_pending_change(self, subscription_id):
        self.clear_calls.append(subscription_id)

    def cancel_subscription(self, subscription_id, at_period_end=True):
        self.cancel_calls.append((subscription_id, at_period_end))

    def parse_event(self, payload, sig_header):
        raise NotImplementedError

    def delete_customer(self, customer_id):
        raise NotImplementedError


def _user(**over):
    fields = dict(id="u1", email="jane@example.com", password_hash="x",
                 display_name="Jane", plan="none", tier="free",
                 stripe_customer_id=None, stripe_subscription_id=None,
                 trial_ends_at=None, current_period_end=None)
    fields.update(over)
    return User(**fields)


def _handler(users, events=None):
    return HandleStripeEvent(users, events or FakeEvents(), PRICE_TO_TIER)


# ------------------------------------------------------- event fixtures

def _event(event_id, event_type, obj):
    return {"id": event_id, "type": event_type, "data": {"object": obj}}


def _sub_items(price_id=PRICE_PREMIUM, period_end=None):
    item = {"price": {"id": price_id}}
    if period_end is not None:
        item["current_period_end"] = period_end
    return {"data": [item]}


CHECKOUT_COMPLETED = _event("evt_checkout_1", "checkout.session.completed", {
    "id": "cs_test_1",
    "client_reference_id": "u1",
    "customer": "cus_1",
    "subscription": "sub_1",
})

SUBSCRIPTION_ACTIVE = _event("evt_sub_1", "customer.subscription.updated", {
    "id": "sub_1",
    "customer": "cus_1",
    "status": "active",
    "trial_end": None,
    "current_period_end": 1750000000,
    "items": _sub_items(PRICE_PREMIUM),
})

SUBSCRIPTION_DELETED = _event("evt_sub_del_1", "customer.subscription.deleted", {
    "id": "sub_1",
    "customer": "cus_1",
    "status": "canceled",
    "trial_end": None,
    "current_period_end": None,
})

INVOICE_FAILED = _event("evt_invoice_1", "invoice.payment_failed", {
    "id": "in_1",
    "customer": "cus_1",
})

UNKNOWN_EVENT = _event("evt_unknown_1", "some.unhandled.event", {})


# ------------------------------------------------------ status -> plan map

def test_status_to_plan_mapping_table():
    assert _STATUS_TO_PLAN == {
        "trialing": ent.PLAN_TRIALING,
        "active": ent.PLAN_ACTIVE,
        "past_due": ent.PLAN_PAST_DUE,
        "canceled": ent.PLAN_CANCELED,
        "unpaid": ent.PLAN_CANCELED,
        "incomplete_expired": ent.PLAN_CANCELED,
        "incomplete": ent.PLAN_NONE,
        "paused": ent.PLAN_PAST_DUE,
    }


# ------------------------------------------------------- HandleStripeEvent

def test_checkout_completed_links_stripe_and_sets_trialing():
    users = FakeUsers([_user()])
    result = _handler(users).execute(application.HandleStripeEventCommand(
        event=CHECKOUT_COMPLETED))
    assert result.ok is True
    u = users.get_user("u1")
    assert u.stripe_customer_id == "cus_1"
    assert u.stripe_subscription_id == "sub_1"
    assert u.plan == ent.PLAN_TRIALING


def test_subscription_updated_maps_status_dates_and_tier():
    users = FakeUsers([_user(stripe_customer_id="cus_1")])
    result = _handler(users).execute(application.HandleStripeEventCommand(
        event=SUBSCRIPTION_ACTIVE))
    assert result.ok is True
    u = users.get_user("u1")
    assert u.plan == ent.PLAN_ACTIVE
    assert u.tier == ent.TIER_PREMIUM   # derived from the price on the item
    assert u.trial_ends_at is None
    assert u.current_period_end == "2025-06-15 15:06:40"


def test_subscription_updated_basic_price_sets_basic_tier():
    users = FakeUsers([_user(stripe_customer_id="cus_1")])
    event = _event("evt_sub_basic", "customer.subscription.updated", {
        "id": "sub_1", "customer": "cus_1", "status": "active",
        "trial_end": None, "current_period_end": 1750000000,
        "items": _sub_items(PRICE_BASIC),
    })
    _handler(users).execute(application.HandleStripeEventCommand(event=event))
    assert users.get_user("u1").tier == ent.TIER_BASIC


def test_subscription_updated_reads_period_end_from_items_fallback():
    """Newer Stripe API versions moved current_period_end off the top-level
    Subscription object onto each item — dispatch should still find it."""
    users = FakeUsers([_user(stripe_customer_id="cus_1")])
    event = _event("evt_sub_items", "customer.subscription.updated", {
        "id": "sub_1", "customer": "cus_1", "status": "trialing",
        "trial_end": 1750000000,
        "items": _sub_items(PRICE_PREMIUM, period_end=1750086400),
    })
    _handler(users).execute(application.HandleStripeEventCommand(event=event))
    u = users.get_user("u1")
    assert u.plan == ent.PLAN_TRIALING
    assert u.current_period_end == "2025-06-16 15:06:40"


def test_subscription_updated_clears_pending_when_scheduled_downgrade_lands():
    # premium subscriber with a scheduled downgrade to basic; the renewal
    # event carries the basic price -> tier syncs to basic and pending clears.
    users = FakeUsers([_user(stripe_customer_id="cus_1", plan=ent.PLAN_ACTIVE,
                             tier=ent.TIER_PREMIUM, pending_tier=ent.TIER_BASIC)])
    event = _event("evt_sub_downgrade", "customer.subscription.updated", {
        "id": "sub_1", "customer": "cus_1", "status": "active",
        "trial_end": None, "current_period_end": 1750000000,
        "items": _sub_items(PRICE_BASIC),
    })
    _handler(users).execute(application.HandleStripeEventCommand(event=event))
    u = users.get_user("u1")
    assert u.tier == ent.TIER_BASIC
    assert u.pending_tier is None


def test_checkout_completed_marks_trial_used():
    """A completed checkout consumes the account's one free trial."""
    users = FakeUsers([_user()])
    _handler(users).execute(application.HandleStripeEventCommand(
        event=CHECKOUT_COMPLETED))
    assert users.get_user("u1").trial_used == 1


def test_trialing_subscription_marks_trial_used():
    users = FakeUsers([_user(stripe_customer_id="cus_1")])
    event = _event("evt_sub_trial", "customer.subscription.updated", {
        "id": "sub_1", "customer": "cus_1", "status": "trialing",
        "trial_end": 1750000000, "items": _sub_items(PRICE_PREMIUM),
    })
    _handler(users).execute(application.HandleStripeEventCommand(event=event))
    assert users.get_user("u1").trial_used == 1


def test_converted_trial_still_marks_trial_used():
    """Stripe keeps trial_end set after a trial converts to active — the
    account has used its trial, so the flag sticks even on an active event."""
    users = FakeUsers([_user(stripe_customer_id="cus_1")])
    event = _event("evt_sub_converted", "customer.subscription.updated", {
        "id": "sub_1", "customer": "cus_1", "status": "active",
        "trial_end": 1750000000, "current_period_end": 1750086400,
        "items": _sub_items(PRICE_PREMIUM),
    })
    _handler(users).execute(application.HandleStripeEventCommand(event=event))
    assert users.get_user("u1").trial_used == 1


def test_subscription_deleted_sets_canceled_and_free_tier():
    users = FakeUsers([_user(stripe_customer_id="cus_1", plan=ent.PLAN_ACTIVE,
                             tier=ent.TIER_PREMIUM, pending_tier=ent.TIER_FREE)])
    result = _handler(users).execute(application.HandleStripeEventCommand(
        event=SUBSCRIPTION_DELETED))
    assert result.ok is True
    u = users.get_user("u1")
    assert u.plan == ent.PLAN_CANCELED
    assert u.tier == ent.TIER_FREE   # dropped back to the free floor
    assert u.pending_tier is None    # pending cancel realized


def test_invoice_payment_failed_sets_past_due_and_preserves_dates():
    users = FakeUsers([_user(stripe_customer_id="cus_1", plan=ent.PLAN_ACTIVE,
                             trial_ends_at="2025-01-01 00:00:00",
                             current_period_end="2025-07-01 00:00:00")])
    result = _handler(users).execute(application.HandleStripeEventCommand(
        event=INVOICE_FAILED))
    assert result.ok is True
    u = users.get_user("u1")
    assert u.plan == ent.PLAN_PAST_DUE
    # dates untouched — the invoice payload doesn't carry them
    assert u.trial_ends_at == "2025-01-01 00:00:00"
    assert u.current_period_end == "2025-07-01 00:00:00"


def test_duplicate_event_id_is_a_noop():
    users = FakeUsers([_user()])
    handler = _handler(users)
    cmd = application.HandleStripeEventCommand(event=CHECKOUT_COMPLETED)
    first = handler.execute(cmd)
    second = handler.execute(cmd)
    assert first.ok is True and first.duplicate is False
    assert second.ok is True and second.duplicate is True
    assert users.get_user("u1").plan == ent.PLAN_TRIALING


def test_unknown_event_type_is_ignored():
    result = _handler(FakeUsers()).execute(application.HandleStripeEventCommand(
        event=UNKNOWN_EVENT))
    assert result.ok is True
    assert result.ignored is True


def test_unknown_customer_is_a_noop_not_a_crash():
    result = _handler(FakeUsers([])).execute(application.HandleStripeEventCommand(
        event=SUBSCRIPTION_ACTIVE))
    assert result.ok is True


def test_checkout_completed_missing_client_reference_id_is_a_noop():
    users = FakeUsers([_user()])
    event = _event("evt_no_ref", "checkout.session.completed", {
        "id": "cs_test_2", "customer": "cus_2", "subscription": "sub_2",
    })
    result = _handler(users).execute(application.HandleStripeEventCommand(event=event))
    assert result.ok is True
    assert users.get_user("u1").plan == "none"    # untouched


# ------------------------------------------------------------ StartCheckout

def test_start_checkout_returns_url_reusing_existing_customer():
    users = FakeUsers([_user(stripe_customer_id="cus_existing")])
    billing = FakeBilling()
    uc = StartCheckout(users, billing, billing_enabled=True)
    result = uc.execute(application.StartCheckoutCommand(user_id="u1", tier="premium"))
    assert result.ok is True
    assert result.url == "https://stripe.test/checkout/cs_123"
    # trial_used defaults to 0 -> first-time subscriber, so with_trial=True.
    assert billing.checkout_calls == [
        ("u1", "jane@example.com", "cus_existing", "premium", True)]


def test_start_checkout_omits_trial_for_prior_trialer():
    """A user who already consumed a free trial (trial_used=1) re-subscribes
    without one — StartCheckout passes with_trial=False."""
    users = FakeUsers([_user(stripe_customer_id="cus_1", trial_used=1)])
    billing = FakeBilling()
    uc = StartCheckout(users, billing, billing_enabled=True)
    result = uc.execute(application.StartCheckoutCommand(user_id="u1", tier="basic"))
    assert result.ok is True
    assert billing.checkout_calls == [
        ("u1", "jane@example.com", "cus_1", "basic", False)]


def test_start_checkout_invalid_tier_rejected():
    uc = StartCheckout(FakeUsers([_user()]), FakeBilling(), billing_enabled=True)
    result = uc.execute(application.StartCheckoutCommand(user_id="u1", tier="free"))
    assert result.ok is False
    assert result.reason == "invalid_tier"


def test_start_checkout_disabled_returns_reason():
    uc = StartCheckout(FakeUsers([_user()]), FakeBilling(), billing_enabled=False)
    result = uc.execute(application.StartCheckoutCommand(user_id="u1", tier="basic"))
    assert result.ok is False
    assert result.reason == "billing_disabled"


def test_start_checkout_unknown_user():
    uc = StartCheckout(FakeUsers([]), FakeBilling(), billing_enabled=True)
    result = uc.execute(application.StartCheckoutCommand(user_id="ghost", tier="basic"))
    assert result.ok is False
    assert result.reason == "user_not_found"


# --------------------------------------------------------------- ChangePlan

def test_change_plan_upgrade_applies_immediately():
    users = FakeUsers([_user(stripe_customer_id="cus_1",
                             stripe_subscription_id="sub_1", plan=ent.PLAN_ACTIVE,
                             tier=ent.TIER_BASIC)])
    billing = FakeBilling()
    uc = ChangePlan(users, billing, billing_enabled=True, tier_prices=TIER_PRICES)
    result = uc.execute(application.ChangePlanCommand(user_id="u1", tier="premium"))
    assert result.ok is True and result.deferred is False
    assert billing.change_calls == [("sub_1", PRICE_PREMIUM)]
    assert billing.schedule_calls == []


def test_change_plan_downgrade_defers_to_period_end():
    users = FakeUsers([_user(stripe_customer_id="cus_1",
                             stripe_subscription_id="sub_1", plan=ent.PLAN_ACTIVE,
                             tier=ent.TIER_PREMIUM)])
    billing = FakeBilling()
    uc = ChangePlan(users, billing, billing_enabled=True, tier_prices=TIER_PRICES)
    result = uc.execute(application.ChangePlanCommand(user_id="u1", tier="basic"))
    assert result.ok is True and result.deferred is True
    assert billing.schedule_calls == [("sub_1", PRICE_BASIC)]
    assert billing.change_calls == []               # not applied now
    assert users.get_user("u1").pending_tier == ent.TIER_BASIC
    assert users.get_user("u1").tier == ent.TIER_PREMIUM  # unchanged until renewal


def test_change_plan_upgrade_drops_a_pending_downgrade():
    users = FakeUsers([_user(stripe_customer_id="cus_1",
                             stripe_subscription_id="sub_1", plan=ent.PLAN_ACTIVE,
                             tier=ent.TIER_BASIC, pending_tier=ent.TIER_FREE)])
    billing = FakeBilling()
    uc = ChangePlan(users, billing, billing_enabled=True, tier_prices=TIER_PRICES)
    result = uc.execute(application.ChangePlanCommand(user_id="u1", tier="premium"))
    assert result.ok is True
    assert billing.clear_calls == ["sub_1"]         # released the schedule first
    assert billing.change_calls == [("sub_1", PRICE_PREMIUM)]
    assert users.get_user("u1").pending_tier is None


def test_change_plan_reselect_current_reverts_pending():
    users = FakeUsers([_user(stripe_customer_id="cus_1",
                             stripe_subscription_id="sub_1", plan=ent.PLAN_ACTIVE,
                             tier=ent.TIER_BASIC, pending_tier=ent.TIER_FREE)])
    billing = FakeBilling()
    uc = ChangePlan(users, billing, billing_enabled=True, tier_prices=TIER_PRICES)
    result = uc.execute(application.ChangePlanCommand(user_id="u1", tier="basic"))
    assert result.ok is True
    assert billing.clear_calls == ["sub_1"]
    assert billing.change_calls == [] and billing.schedule_calls == []
    assert users.get_user("u1").pending_tier is None


def test_change_plan_without_subscription_rejected():
    users = FakeUsers([_user()])
    uc = ChangePlan(users, FakeBilling(), billing_enabled=True, tier_prices=TIER_PRICES)
    result = uc.execute(application.ChangePlanCommand(user_id="u1", tier="premium"))
    assert result.ok is False
    assert result.reason == "no_subscription"


def test_change_plan_invalid_tier_rejected():
    users = FakeUsers([_user(stripe_subscription_id="sub_1")])
    uc = ChangePlan(users, FakeBilling(), billing_enabled=True, tier_prices=TIER_PRICES)
    result = uc.execute(application.ChangePlanCommand(user_id="u1", tier="free"))
    assert result.ok is False
    assert result.reason == "invalid_tier"


def test_change_plan_disabled_returns_reason():
    uc = ChangePlan(FakeUsers([_user()]), FakeBilling(), billing_enabled=False,
                    tier_prices=TIER_PRICES)
    result = uc.execute(application.ChangePlanCommand(user_id="u1", tier="premium"))
    assert result.ok is False
    assert result.reason == "billing_disabled"


# --------------------------------------------------------------- CancelPlan

def test_cancel_plan_cancels_at_period_end():
    users = FakeUsers([_user(stripe_subscription_id="sub_1", plan=ent.PLAN_ACTIVE,
                             tier=ent.TIER_PREMIUM)])
    billing = FakeBilling()
    uc = CancelPlan(users, billing, billing_enabled=True)
    result = uc.execute(application.CancelPlanCommand(user_id="u1"))
    assert result.ok is True
    assert billing.cancel_calls == [("sub_1", True)]
    # A cancel is a deferred downgrade to Free — recorded for the pending UI.
    assert users.get_user("u1").pending_tier == ent.TIER_FREE


def test_cancel_plan_without_subscription_rejected():
    uc = CancelPlan(FakeUsers([_user()]), FakeBilling(), billing_enabled=True)
    result = uc.execute(application.CancelPlanCommand(user_id="u1"))
    assert result.ok is False
    assert result.reason == "no_subscription"


def test_cancel_plan_disabled_returns_reason():
    uc = CancelPlan(FakeUsers([_user()]), FakeBilling(), billing_enabled=False)
    result = uc.execute(application.CancelPlanCommand(user_id="u1"))
    assert result.ok is False
    assert result.reason == "billing_disabled"


# -------------------------------------------------------------- RevertChange

def test_revert_change_clears_pending_and_schedule():
    users = FakeUsers([_user(stripe_subscription_id="sub_1", plan=ent.PLAN_ACTIVE,
                             tier=ent.TIER_PREMIUM, pending_tier=ent.TIER_BASIC)])
    billing = FakeBilling()
    uc = RevertChange(users, billing, billing_enabled=True)
    result = uc.execute(application.RevertChangeCommand(user_id="u1"))
    assert result.ok is True
    assert billing.clear_calls == ["sub_1"]
    assert users.get_user("u1").pending_tier is None


def test_revert_change_without_subscription_rejected():
    uc = RevertChange(FakeUsers([_user()]), FakeBilling(), billing_enabled=True)
    result = uc.execute(application.RevertChangeCommand(user_id="u1"))
    assert result.ok is False
    assert result.reason == "no_subscription"


def test_revert_change_disabled_returns_reason():
    uc = RevertChange(FakeUsers([_user()]), FakeBilling(), billing_enabled=False)
    result = uc.execute(application.RevertChangeCommand(user_id="u1"))
    assert result.ok is False
    assert result.reason == "billing_disabled"


# ---------------------------------------------------------------- routes

def test_webhook_bad_signature_returns_400(client, monkeypatch):
    def fake_parse(payload, sig_header):
        raise InvalidInput("bad signature")
    monkeypatch.setattr(wiring.billing_gateway, "parse_event", fake_parse)
    resp = client.post("/billing/webhook", content=b"{}",
                       headers={"stripe-signature": "bad"})
    assert resp.status_code == 400


def test_webhook_valid_signature_returns_200(client, monkeypatch):
    monkeypatch.setattr(wiring.billing_gateway, "parse_event",
                        lambda payload, sig_header: UNKNOWN_EVENT)
    resp = client.post("/billing/webhook", content=b"{}",
                       headers={"stripe-signature": "good"})
    assert resp.status_code == 200
    assert resp.json() == {"received": True}


def test_checkout_route_requires_login(client):
    resp = client.post("/billing/checkout", json={"tier": "premium"})
    assert resp.status_code == 401


def test_change_route_requires_login(client):
    resp = client.post("/billing/change", json={"tier": "premium"})
    assert resp.status_code == 401


def test_cancel_route_requires_login(client):
    resp = client.post("/billing/cancel")
    assert resp.status_code == 401


def test_revert_route_requires_login(client):
    resp = client.post("/billing/revert")
    assert resp.status_code == 401


def test_success_page_renders(client):
    resp = client.get("/billing/success")
    assert resp.status_code == 200
    assert "Subscription active" in resp.text


def test_change_route_switches_tier(auth_client, monkeypatch):
    """POST /billing/change on a subscribed user drives the on-site tier
    switch via the gateway (proration handled Stripe-side)."""
    client, user, _pw = auth_client
    wiring.users.link_stripe(user["id"], "cus_1", "sub_1")
    wiring.users.set_plan(user["id"], ent.PLAN_ACTIVE, None, None)
    wiring.users.set_tier(user["id"], ent.TIER_BASIC)
    billing = FakeBilling()
    monkeypatch.setattr(wiring, "change_plan", ChangePlan(
        wiring.users, billing, billing_enabled=True, tier_prices=TIER_PRICES))
    resp = client.post("/billing/change", json={"tier": "premium"})
    assert resp.status_code == 200
    assert billing.change_calls == [("sub_1", PRICE_PREMIUM)]


def test_cancel_route_cancels_subscription(auth_client, monkeypatch):
    client, user, _pw = auth_client
    wiring.users.link_stripe(user["id"], "cus_1", "sub_1")
    wiring.users.set_plan(user["id"], ent.PLAN_ACTIVE, None, None)
    billing = FakeBilling()
    monkeypatch.setattr(wiring, "cancel_plan",
                        CancelPlan(wiring.users, billing, billing_enabled=True))
    resp = client.post("/billing/cancel")
    assert resp.status_code == 200
    assert billing.cancel_calls == [("sub_1", True)]


# --------------------------------------------------------- happy path e2e

def test_full_signup_to_active_subscription_via_webhooks(auth_client, monkeypatch):
    """Real signup (auth_client) -> checkout.session.completed webhook links
    Stripe ids + sets trialing -> customer.subscription.updated syncs the real
    status/dates/tier. Asserts directly against the users table."""
    client, user, _password = auth_client
    user_id = user["id"]

    checkout_event = _event("evt_e2e_checkout", "checkout.session.completed", {
        "id": "cs_e2e", "client_reference_id": user_id,
        "customer": "cus_e2e", "subscription": "sub_e2e",
    })
    monkeypatch.setattr(wiring.billing_gateway, "parse_event",
                        lambda payload, sig_header: checkout_event)
    resp = client.post("/billing/webhook", content=b"{}",
                       headers={"stripe-signature": "sig"})
    assert resp.status_code == 200

    row = users_repo.get_user(user_id)
    assert row["stripe_customer_id"] == "cus_e2e"
    assert row["stripe_subscription_id"] == "sub_e2e"
    assert row["plan"] == ent.PLAN_TRIALING

    # The subscription webhook carries the price; the handler is wired with
    # the real config.STRIPE_PRICE_TO_TIER map. Tests run with billing off / no
    # configured prices, so the tier stays free — assert plan/date sync here
    # and cover price->tier in the unit tests above.
    updated_event = _event("evt_e2e_updated", "customer.subscription.updated", {
        "id": "sub_e2e", "customer": "cus_e2e", "status": "active",
        "trial_end": None, "current_period_end": 1750000000,
        "items": {"data": [{"price": {"id": "price_unmapped"}}]},
    })
    monkeypatch.setattr(wiring.billing_gateway, "parse_event",
                        lambda payload, sig_header: updated_event)
    resp = client.post("/billing/webhook", content=b"{}",
                       headers={"stripe-signature": "sig"})
    assert resp.status_code == 200

    row = users_repo.get_user(user_id)
    assert row["plan"] == ent.PLAN_ACTIVE
    assert row["current_period_end"] == "2025-06-15 15:06:40"

    # duplicate delivery of the same event id is a no-op, not a re-apply
    resp = client.post("/billing/webhook", content=b"{}",
                       headers={"stripe-signature": "sig"})
    assert resp.status_code == 200
    assert users_repo.get_user(user_id)["plan"] == ent.PLAN_ACTIVE
