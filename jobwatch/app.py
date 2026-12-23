"""Thin FastAPI factory: builds the app, mounts static files, registers the
NotAuthenticated exception handler, includes every presentation-layer
router, and wires the startup hook (db init + APScheduler poll loop).

Route handlers themselves live in jobwatch/presentation/http/*_routes.py;
HTML rendering lives in jobwatch/presentation/html/. See
jobwatch/presentation/__init__.py for the package layout.

Run: uvicorn jobwatch.app:app --host 0.0.0.0 --port 8080
"""
import asyncio
import logging
import re

import sentry_sdk
from fastapi import FastAPI, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from .container import config, sunset, wiring
from .domain.errors import NotAuthenticated
from .infrastructure import apscheduler_runner
from .infrastructure import db as db_connection
from .infrastructure.sqlite.sessions import prune_expired
from .presentation.http import (account_routes, admin_routes, auth_routes,
                                billing_routes, dashboard_routes, found_routes,
                                poll_routes, profile_routes, public_routes,
                                tailor_routes)
from .presentation.http._poll_guard import (_guarded_digest,
                                            _guarded_engagement_nudges,
                                            _guarded_poll,
                                            _guarded_weekly_signups)

logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s %(name)s %(levelname)s %(message)s")
log = logging.getLogger("jobwatch.app")

WEBHOOK_TOKEN = config.WEBHOOK_TOKEN

# Error tracking only (traces_sample_rate=0) — no-op when SENTRY_DSN is
# unset, sentry_sdk is safe to call uninitialized everywhere else.
#
# PII scrub: the default LoggingIntegration turns every log.error into a
# Sentry event and INFO+ logs into breadcrumbs, and several of ours embed a
# user's email or a reset/confirm link (which carries an auth token). We
# strip both from event messages, log entries, and breadcrumbs in before_send
# / before_breadcrumb so that data never leaves the box — this app is
# ZDR-positioned and emails + tokens must not land in a third party.
_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
# token-bearing query params (?token=…, &code=…) and bare reset/confirm links
_TOKEN_RE = re.compile(r"([?&](?:token|code|t|invite)=)[^&\s\"']+", re.I)


def _scrub(text):
    if not isinstance(text, str):
        return text
    text = _EMAIL_RE.sub("[email]", text)
    return _TOKEN_RE.sub(r"\1[redacted]", text)


def _scrub_event(event, _hint):
    if event.get("message"):
        event["message"] = _scrub(event["message"])
    log_msg = event.get("logentry", {})
    if log_msg.get("message"):
        log_msg["message"] = _scrub(log_msg["message"])
    req = event.get("request", {})
    if req.get("query_string"):
        req["query_string"] = _scrub(req["query_string"])
    if req.get("url"):
        req["url"] = _scrub(req["url"])
    return event


def _scrub_breadcrumb(crumb, _hint):
    if crumb.get("message"):
        crumb["message"] = _scrub(crumb["message"])
    return crumb


if config.SENTRY_DSN:
    sentry_sdk.init(
        dsn=config.SENTRY_DSN,
        traces_sample_rate=0.0,
        # Quota safety net: caps crash-loop damage (see db.py init()'s retry
        # docstring) to a fraction of events instead of burning the whole
        # free-tier allowance in minutes.
        sample_rate=config.SENTRY_SAMPLE_RATE,
        environment=config.SENTRY_ENVIRONMENT,
        release=config.SENTRY_RELEASE or None,
        send_default_pii=False,
        before_send=_scrub_event,
        before_breadcrumb=_scrub_breadcrumb,
    )

class _CachedStaticFiles(StaticFiles):
    """StaticFiles + a Cache-Control header so browsers/Cloudflare hold fonts
    and og.png instead of refetching. 7 days rather than a 1-year immutable
    cache because the assets are NOT fingerprinted — a shorter window means a
    changed font recovers within a week without a filename bump."""
    def file_response(self, *args, **kwargs):
        resp = super().file_response(*args, **kwargs)
        resp.headers["Cache-Control"] = "public, max-age=604800"
        return resp


app = FastAPI(title="Hired Watch")
# Compress HTML/CSS/JSON at the origin (the ~15 KB inline landing CSS gzips
# well). Cloudflare can also brotli on top; this is the in-repo guarantee.
app.add_middleware(GZipMiddleware, minimum_size=500)
app.mount("/static", _CachedStaticFiles(directory="static"), name="static")


@app.middleware("http")
async def _request_timeout(request: Request, call_next):
    """Hard ceiling on request duration, just under Cloudflare's fixed ~100s
    edge cap (config.REQUEST_TIMEOUT_S). A slow inline handler (e.g. an LLM
    tool) then gets a clean origin-produced 504 with a real message instead of
    a Cloudflare-branded one — and no request silently rides past the edge.
    Note: sync handlers run in a threadpool, so on timeout the client is freed
    immediately while the worker thread finishes on its own (bounded by
    OPENROUTER_TIMEOUT_S et al.); the request just no longer holds the client
    or the edge connection open. Set REQUEST_TIMEOUT_S=0 to disable."""
    if config.REQUEST_TIMEOUT_S <= 0:
        return await call_next(request)
    try:
        return await asyncio.wait_for(
            call_next(request), timeout=config.REQUEST_TIMEOUT_S)
    except asyncio.TimeoutError:
        log.error("request exceeded %.0fs and was cut off: %s %s",
                  config.REQUEST_TIMEOUT_S, request.method, request.url.path)
        return PlainTextResponse(
            "The server took too long to respond. Please try again.",
            status_code=504)


@app.middleware("http")
async def _sunset_gate(request: Request, call_next):
    """Refuse whatever the shutdown phase has turned off (container/sunset.py)."""
    if sunset.blocks(request.method, request.url.path):
        if request.method in ("GET", "HEAD"):
            return RedirectResponse("/", status_code=303)
        return PlainTextResponse(
            f"Hired Watch is shutting down (last day: {sunset.date_text()}). "
            "This feature is no longer available.", status_code=410)
    return await call_next(request)


for _router in (public_routes.router, auth_routes.router, dashboard_routes.router,
               profile_routes.router, account_routes.router, poll_routes.router,
               tailor_routes.router, found_routes.router, billing_routes.router,
               admin_routes.router):
    app.include_router(_router)


@app.on_event("startup")
def startup():
    db_connection.init()
    prune_expired()
    wiring.seed_admins()
    if not WEBHOOK_TOKEN:
        log.warning("WEBHOOK_TOKEN is empty — signups will be impossible")
    if config.CLAUDE_CODE_OAUTH_TOKEN_SET and config.BILLING_ENABLED:
        # A Claude subscription OAuth token is a personal entitlement, not a
        # metered/billable credential — it must never be the thing serving
        # requests for customers who are paying real money (BILLING_ENABLED
        # means Stripe is wired up). Loud, not fatal: don't crash a running
        # deployment over a misconfiguration that's easy to miss otherwise.
        log.error("CLAUDE_CODE_OAUTH_TOKEN is set while billing is enabled — "
                  "a Claude subscription token must not serve paying users; "
                  "use metered API keys (ANTHROPIC_API_KEY) instead. This "
                  "deployment is misconfigured.")
    apscheduler_runner.start(_guarded_poll, _guarded_digest,
                             _guarded_weekly_signups, _guarded_engagement_nudges)


@app.exception_handler(NotAuthenticated)
def _not_authenticated(request: Request, exc: NotAuthenticated):
    p = request.url.path
    if p.startswith(("/api/", "/poll", "/status", "/tailor", "/billing/checkout",
                     "/billing/change", "/billing/cancel", "/billing/revert")):
        return PlainTextResponse("not signed in", status_code=401)
    nxt = f"?next={p}" if p not in ("/", "/login") else ""
    return RedirectResponse(f"/login{nxt}", status_code=303)
