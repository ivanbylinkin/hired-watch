"""Stripe checkout + on-site plan-change + webhook endpoints.

Stripe handles the payment method only: /billing/checkout starts a Checkout
Session (front-end reads {"url": ...} and redirects itself), while
/billing/change (upgrade/downgrade between tiers) and /billing/cancel drive
the subscription via the Stripe API from our own UI — there is no Stripe-
hosted Billing Portal. All three are session-authenticated JSON endpoints,
matching how other POST endpoints in this app respond (see account_routes.py)
rather than issuing a 302 straight from here.

/billing/webhook has NO session/auth dependency (Stripe calls it directly)
and must always answer 200 once the payload's signature checks out and
HandleStripeEvent ran — including for duplicates and event types this app
doesn't handle — or Stripe retries the delivery forever. A bad signature is
the one case that gets a non-200 (400): that's Stripe telling *us*
something's misconfigured, not a delivery to retry.
"""
import logging

import sentry_sdk
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse

from ... import application
from ...container import wiring
from ...domain.errors import InvalidInput
from ..html import templates
from ._auth import require_user

router = APIRouter()
log = logging.getLogger("jobwatch.presentation.billing")


async def _tier_from_body(request: Request) -> str:
    """Read {"tier": "..."} from a JSON body, defaulting to premium when the
    body is absent/unparseable (the front-end always sends one; this is just
    defense so a missing body doesn't 500 before StartCheckout/ChangePlan can
    return their own invalid_tier reason)."""
    try:
        body = await request.json()
    except Exception:
        return "premium"
    return (body or {}).get("tier", "premium")


@router.post("/billing/checkout")
async def start_checkout(request: Request):
    user = require_user(request)
    tier = await _tier_from_body(request)
    result = wiring.start_checkout.execute(
        application.StartCheckoutCommand(user_id=user["id"], tier=tier))
    if not result.ok:
        raise HTTPException(400, result.reason)
    return {"url": result.url}


@router.post("/billing/change")
async def change_plan(request: Request):
    user = require_user(request)
    tier = await _tier_from_body(request)
    result = wiring.change_plan.execute(
        application.ChangePlanCommand(user_id=user["id"], tier=tier))
    if not result.ok:
        raise HTTPException(400, result.reason)
    return {"ok": True}


@router.post("/billing/cancel")
def cancel_plan(request: Request):
    user = require_user(request)
    result = wiring.cancel_plan.execute(
        application.CancelPlanCommand(user_id=user["id"]))
    if not result.ok:
        raise HTTPException(400, result.reason)
    return {"ok": True}


@router.post("/billing/revert")
def revert_change(request: Request):
    """Undo a scheduled plan change before it takes effect ("Keep current
    plan"). Releases the Stripe schedule / un-cancels and clears pending_tier."""
    user = require_user(request)
    result = wiring.revert_change.execute(
        application.RevertChangeCommand(user_id=user["id"]))
    if not result.ok:
        raise HTTPException(400, result.reason)
    return {"ok": True}


@router.get("/billing/success", response_class=HTMLResponse)
def billing_success():
    # Legacy landing (Checkout's success_url now returns straight to
    # /settings?upgraded=1#billing); kept for any old links, CTA points at the
    # Billing tab so every completion funnels back to the same place.
    return HTMLResponse(templates.page(
        "Subscription active",
        '<div class="rise" style="max-width:620px;margin:0 auto;'
        'padding:60px 24px">'
        '<h1>Subscription active</h1>'
        '<p>You&rsquo;re all set — '
        '<a href="/settings?upgraded=1#billing">view your plan</a>.</p></div>'))


@router.post("/billing/webhook")
async def stripe_webhook(request: Request):
    payload = await request.body()
    sig_header = request.headers.get("stripe-signature", "")
    try:
        event = wiring.billing_gateway.parse_event(payload, sig_header)
    except InvalidInput as exc:
        log.warning("stripe webhook signature check failed: %s", exc)
        raise HTTPException(400, "invalid signature") from exc
    try:
        wiring.handle_stripe_event.execute(
            application.HandleStripeEventCommand(event=event))
    except Exception as exc:
        log.exception("stripe webhook handling crashed for event %s",
                      event.get("id"))
        sentry_sdk.capture_exception(exc)
        raise HTTPException(500, "webhook handling failed") from exc
    return JSONResponse({"received": True})
