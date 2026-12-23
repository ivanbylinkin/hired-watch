"""GET / is the single handler for both the anonymous landing page and the
signed-in dashboard (rather than splitting the branch into two routes) — the
same path needs to serve both depending on session state, and one handler
owning "/" avoids two routers racing to register it. Also settings, the
onboarding wizard's /welcome, and the poll-status JSON endpoint.
"""
from dataclasses import asdict

from fastapi import APIRouter, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from ... import application
from ...container import config, sunset, wiring
from ...domain import entitlements as ent
from ..html import (billing_ui, landing_ui, settings_ui, sunset_ui, ui,
                    wizard_ui)
from ._auth import require_user, session_user
from ._shared import beta_active_now, signup_is_invite_only, waitlist_wave

router = APIRouter()

NTFY_PUBLIC_URL = config.NTFY_PUBLIC_URL or config.NTFY_URL

_PLAN_LABELS = {
    ent.PLAN_NONE: "None",
    ent.PLAN_TRIALING: "Trial",
    ent.PLAN_ACTIVE: "Active",
    ent.PLAN_PAST_DUE: "Payment failed",
    ent.PLAN_CANCELED: "Canceled",
    ent.PLAN_COMPED: "Comped",
}


def _billing_view(user) -> dict:
    """Settings page "Billing" section data — only built when
    config.BILLING_ENABLED (see the settings route below). `tier` is the
    user's effective tier (from the entitlement, so a lapsed Premium reads as
    Free); `has_subscription` decides whether a tier card offers Checkout
    (no sub) or an on-site switch/cancel (live sub)."""
    entitlement = wiring.get_entitlement.execute(user.id)
    return {
        "plan": user.plan,
        "plan_label": _PLAN_LABELS.get(user.plan, user.plan),
        "tier": entitlement.tier,
        "trial_ends_at": user.trial_ends_at,
        "current_period_end": user.current_period_end,
        "has_customer": bool(user.stripe_customer_id),
        "has_subscription": bool(user.stripe_subscription_id),
        # A scheduled switch (deferred downgrade/cancel) not yet applied; takes
        # effect at current_period_end. None = no pending change.
        "pending_tier": user.pending_tier,
        "pending_effective_at": user.current_period_end,
        # While beta is on, the Billing tab mirrors /pricing: banner, struck
        # prices, blocked plan-change CTAs (everyone's unlocked already).
        "beta": beta_active_now(),
    }


def _usage_view(user_id: str) -> dict:
    """Settings page "Usage" section data — always built, unlike
    _billing_view above (see the settings route below): quota caps apply in
    household deployments too (config.BILLING_ENABLED off just means every
    user's entitlement is the single active/comped tier — see
    GetEntitlement's billing-disabled branch), so there's no "off" state to
    hide this behind. fallback_daily_limit is appended for the cap-behavior
    copy (settings_ui._usage_section_html) since that's a static config
    value, not part of GetUsageSummary's per-user Dto."""
    view = asdict(wiring.get_usage_summary.execute(user_id))
    view["fallback_daily_limit"] = config.FALLBACK_DAILY_LIMIT
    return view


def _dashboard_banner(user_id: str) -> str:
    """The nudge rendered under the dashboard nav, or "" for none.

    Checked first, regardless of config.BILLING_ENABLED: an unconfirmed
    email (only ever possible via an Instant Access Mode signup —
    application.SignUp's instant-access branch starts a session without
    requiring the confirm click first; every other signup path confirms
    before a session exists at all) gets a "confirm your email" nudge in
    every deployment, household ones included.

    Everything below that IS gated behind config.BILLING_ENABLED (household
    deployments stay banner-free otherwise — the household-mode invariant).
    Three states:
      - trialing: a countdown bar (paid tier is on trial).
      - past_due: a "payment failed — you're on Free" nudge (the paid sub
        lapsed; the user is not locked out, just dropped to the Free tier).
    Everyone else — Free users, and active Basic/Premium subscribers — sees
    nothing, since Free is a usable tier now rather than a lockout."""
    full_user = wiring.users.get_user(user_id)
    if not full_user:
        return ""
    if not full_user.email_confirmed_at:
        return billing_ui.unverified_banner(full_user.email)
    if not config.BILLING_ENABLED:
        return ""
    if full_user.plan == ent.PLAN_TRIALING:
        remaining = billing_ui.days_left(full_user.trial_ends_at)
        if remaining is not None:
            entitlement = wiring.get_entitlement.execute(user_id)
            return billing_ui.trial_bar(remaining, entitlement.tier)
    if full_user.plan == ent.PLAN_PAST_DUE:
        return billing_ui.payment_failed_bar()
    # Contextual upsell: a non-Premium user who's used >=80% of their monthly
    # evaluation cap gets a nudge toward a bigger plan.
    entitlement = wiring.get_entitlement.execute(user_id)
    if entitlement.tier != ent.TIER_PREMIUM:
        ev = wiring.get_usage_summary.execute(user_id).evaluations
        if ev.limit > 0 and ev.used_this_month >= 0.8 * ev.limit:
            return billing_ui.upsell_bar(ev.used_this_month, ev.limit)
    return ""


def _profile_dict(prof) -> dict:
    """settings_ui.render_settings/wizard_ui.render_welcome expect the old
    db.get_profile dict shape (a "searches" key of plain dicts, not the
    Profile entity's searches_json + .searches() method)."""
    if prof is None:
        return {}
    d = asdict(prof)
    d["searches"] = [asdict(s) for s in prof.searches()]
    return d


@router.get("/", response_class=HTMLResponse)
def dashboard(request: Request,
              min_fit: int = Query(70, alias="min", ge=0, le=100),
              sort: str = Query("found"),
              q: str = Query("", max_length=200),
              tailored: int = Query(0, ge=0, le=1),
              fresh: int = Query(0, ge=0, le=1)):
    user = session_user(request)
    if not user:
        if sunset.closing():
            return HTMLResponse(sunset_ui.render_sunset())
        invite_only = signup_is_invite_only()
        return HTMLResponse(landing_ui.render_landing(
            waitlist_mode=invite_only,
            wave=waitlist_wave() if invite_only else None))
    result = wiring.get_dashboard.execute(application.GetDashboardCommand(
        user_id=user["id"], min_fit=min_fit, q=q.strip(), tailored_only=bool(tailored)))
    jobs = result.jobs
    for j in jobs:
        j["fresh"] = ui.is_fresh(j.get("date_posted"))
    if fresh:
        jobs = [j for j in jobs if j["fresh"]]
    jobs = ui.sort_jobs(jobs, sort)
    return HTMLResponse(ui.render_dashboard(user, jobs, min_fit, result.tailorable,
                                            result.history, result.needs_setup,
                                            result.coverable,
                                            sort=sort, q=q.strip(),
                                            tailored=bool(tailored),
                                            fresh_only=bool(fresh),
                                            banner_html=_dashboard_banner(user["id"])))


@router.get("/settings", response_class=HTMLResponse)
def settings(request: Request, upgraded: int = Query(0, ge=0, le=1)):
    user = require_user(request)
    prof = _profile_dict(wiring.profiles.get_profile(user["id"]))
    billing = None
    if config.BILLING_ENABLED:
        full_user = wiring.users.get_user(user["id"])
        if full_user:
            billing = _billing_view(full_user)
            # Set by Stripe Checkout's success_url when a subscribe completes;
            # drives the one-shot confirmation flash on the Billing tab.
            billing["just_upgraded"] = bool(upgraded)
    usage = _usage_view(user["id"])
    return HTMLResponse(settings_ui.render_settings(
        user, prof, wiring.profiles.get_resume_md(user["id"]), NTFY_PUBLIC_URL,
        usage, billing=billing))


@router.get("/pricing", response_class=HTMLResponse)
def pricing(request: Request):
    # A billing surface: in household deployments (billing off) there's no
    # plan to sell, so send them back to the dashboard rather than 404.
    if not config.BILLING_ENABLED:
        return RedirectResponse("/", status_code=303)
    beta_on = beta_active_now()
    user = session_user(request)
    if not user:
        # Same page for the public — only the CTAs (→ /signup) and the header
        # chrome differ from the signed-in view.
        return HTMLResponse(billing_ui.render_pricing(
            None, anon=True, beta_active=beta_on))
    full_user = wiring.users.get_user(user["id"])
    entitlement = wiring.get_entitlement.execute(user["id"])
    return HTMLResponse(billing_ui.render_pricing(
        user, current_tier=entitlement.tier,
        has_subscription=bool(full_user and full_user.stripe_subscription_id),
        beta_active=beta_on))


@router.get("/welcome", response_class=HTMLResponse)
def welcome(request: Request):
    user = require_user(request)
    prof = _profile_dict(wiring.profiles.get_profile(user["id"]))
    show_banner = False
    trial_intent = False
    if config.BILLING_ENABLED:
        # Nudge non-Premium users toward an upgrade (Free/Basic don't get the
        # tailoring/cover-letter tools the wizard sets up).
        entitlement = wiring.get_entitlement.execute(user["id"])
        non_premium = entitlement.tier != ent.TIER_PREMIUM
        # Came in via a "start trial" CTA (?intent=trial set the cookie at
        # signup): show the trial CTA instead of the generic upgrade banner.
        trial_intent = non_premium and request.cookies.get("jw_intent") == "trial"
        show_banner = non_premium and not trial_intent
    resp = HTMLResponse(wizard_ui.render_welcome(
        user, prof, wiring.profiles.get_resume_md(user["id"]),
        show_subscribe_banner=show_banner, trial_intent=trial_intent))
    if request.cookies.get("jw_intent"):
        # One-shot: clear it so a later /welcome visit isn't nagged.
        resp.delete_cookie("jw_intent")
    return resp


@router.get("/status")
def poll_status(request: Request):
    user = require_user(request)
    return wiring.get_status.execute(user["id"])
