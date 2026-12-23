"""Route-layer helpers shared by more than one router.

_set_session_cookie is used by auth_routes (login/confirm) and
account_routes (change_password). _actor resolves the acting user from
either a session cookie (web UI) or an action token (?at=, carried by ntfy
notification buttons) and is used by tailor_routes' tailor/cover/pdf/docx/
edit endpoints. require_feature is the premium-only gate for the LLM-extra
endpoints (tailor/cover/upload/assist) — see its own docstring. rate_capped/
turnstile_ok back the abuse-defense checks auth_routes applies to signup/
resend-confirmation/forgot.
"""
import logging
from datetime import datetime, timezone

import requests
from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse

from ...container import config, wiring
from ...domain.entitlements import Entitlement
from ._auth import SESSION_COOKIE, SESSION_TTL_DAYS, require_user, user_for_action_token

log = logging.getLogger("jobwatch.presentation.http._shared")

COOKIE_SECURE = config.COOKIE_SECURE
TURNSTILE_VERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"


def beta_waitlist_active() -> bool:
    """True when the beta user cap is on (BETA_USER_CAP > 0) and reached —
    the landing page and GET /signup switch to waitlist capture. Reads
    config.BETA_USER_CAP live (not a module alias) so tests can monkeypatch
    it; cap 0 (default) short-circuits without touching the db."""
    cap = config.BETA_USER_CAP
    return cap > 0 and wiring.users.count_users() >= cap


def signup_is_invite_only() -> bool:
    """True when a public visitor with no invite token should see the waitlist
    capture page instead of the signup form: always in "waitlist" mode (signup
    needs a per-user token), or once the beta cap is reached in any mode."""
    return config.SIGNUP_MODE == "waitlist" or beta_waitlist_active()


def beta_mode() -> dict:
    """Admin-set beta state for UI copy (landing + pricing banner/countdown).
    Keys: active (bool), ends_at (UTC ISO with trailing 'Z', or "" when none),
    note (str). Returns an empty dict when never set. Stored in the poll_state
    KV under 'beta_mode' (admin_routes.admin_beta writes it); reads live so an
    admin change shows at once. The entitlement-side gate is wiring._beta_active
    (which also honors ends_at); this helper is display-only."""
    return wiring.poll_state.get_kv("beta_mode") or {}


def beta_active_now() -> bool:
    """True when beta is on AND its end date (if any) hasn't passed — the same
    rule wiring._beta_active enforces, for presentation code that needs the
    live boolean (banner visibility, CTA copy)."""
    kv = beta_mode()
    if not kv.get("active"):
        return False
    ends = kv.get("ends_at")
    if ends:
        try:
            if datetime.now(timezone.utc) >= datetime.fromisoformat(
                    ends.replace("Z", "+00:00")):
                return False
        except ValueError:
            pass
    return True


def waitlist_wave() -> dict:
    """Admin-set next-invite-wave announcement shown on the waitlist page and
    (in waitlist mode) the landing hero. Keys: next_wave_at (UTC ISO with a
    trailing 'Z', or "" when cleared), spots (int|None), note (str). Returns an
    empty dict when never set. Stored in the poll_state KV under 'waitlist_wave'
    (admin_routes.py writes it); reads live so an admin change shows at once."""
    return wiring.poll_state.get_kv("waitlist_wave") or {}


def instant_access_open() -> bool:
    """True when admin-set Instant Access Mode currently has a slot open —
    read-only (does NOT consume a slot; that only happens once, inside
    SignUp.execute() via wiring._instant_access_try_consume). Used by GET
    /signup to decide whether to render the real signup form instead of the
    waitlist capture page even though signup_is_invite_only() is True."""
    kv = wiring.poll_state.get_kv("instant_access_mode") or {}
    return bool(kv.get("active")) and (kv.get("remaining") or 0) > 0


def _set_session_cookie(resp, raw: str):
    resp.set_cookie(SESSION_COOKIE, raw,
                    max_age=SESSION_TTL_DAYS * 24 * 3600,
                    httponly=True, samesite="lax", secure=COOKIE_SECURE)


def _actor(request: Request, at: str) -> dict:
    """Resolve the acting user from a session cookie (web UI) or an
    action token (?at=, carried by ntfy notification buttons)."""
    if at:
        user = user_for_action_token(at)
        if user:
            return user
        raise HTTPException(401, "bad action token")
    return require_user(request)


def require_feature(entitlement: Entitlement, kind: str) -> JSONResponse | None:
    """Premium-only feature gate: None if the user's plan includes `kind`,
    else a ready-to-return 402 "upgrade to Premium" JSON response.

    Billing off (household deployments, existing test suite) always returns
    None. Billing on gates by the tier's own limit for `kind`: Free and Basic
    carry 0 for the premium extras (tailor/cover/upload/assist), so a 0 limit
    means "not on your plan" -> 402; Premium carries a positive limit and the
    per-day quota (bump_usage) does the rest. Pass an already-resolved
    entitlement (every caller has one for the subsequent quota check)."""
    if not config.BILLING_ENABLED:
        return None
    if entitlement.limits.get(kind, 0) > 0:
        return None
    return JSONResponse({"error": "upgrade to Premium"}, status_code=402)


def _today_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def rate_capped(bucket: str, key: str, limit: int) -> bool:
    """True if this (bucket, key) already spent its durable daily cap for
    today (infrastructure.sqlite.rate_events, via wiring.rate_counters) — the
    persistent backstop behind _auth.rate_limited's in-memory burst limiter,
    which resets on restart and doesn't hold across workers. Always
    increments (counts the attempt) even when it returns True."""
    return not wiring.rate_counters.increment(bucket, key, _today_utc(), limit)


def turnstile_ok(request: Request, token: str) -> bool:
    """Verify a Cloudflare Turnstile response token. Disabled entirely (True,
    no network call) when TURNSTILE_SECRET_KEY is unset — the default, and
    what every household deployment keeps.

    Deliberately fails OPEN on a network error (timeout, DNS, Cloudflare
    outage) rather than blocking every signup/email-recovery flow if
    Turnstile itself is unreachable: availability for real users outweighs
    strictness against bots for this particular check, which is one layer
    among several (disposable-email blocklist, durable per-IP/per-address
    daily caps) rather than the only line of defense. A verification result
    of success=False (a real bot-check failure, not a network error) still
    rejects normally.
    """
    if not config.TURNSTILE_SECRET_KEY:
        return True
    try:
        resp = requests.post(TURNSTILE_VERIFY_URL, data={
            "secret": config.TURNSTILE_SECRET_KEY,
            "response": token,
            "remoteip": request.client.host if request.client else "",
        }, timeout=3)
        return bool(resp.json().get("success"))
    except Exception as e:
        log.warning("Turnstile verification failed open (network error): %s", e)
        return True
