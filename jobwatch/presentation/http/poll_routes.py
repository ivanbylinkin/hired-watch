"""Skip acts on the requesting user only: the shared scheduler keeps running
for everyone else; a skipping user is dropped from scheduled cycles
(ProfileRepo.list_pollable_profiles) and mid-cycle at the next loop boundary
(PollUser._poll_user's honor_skip check), then auto-resumes when their
poll_skip_until lapses. Pause is an open-ended skip that only lifts on
POST /poll/resume. Skip/pause are the user's only polling controls — there is
no user-facing "run now", so a user can only ever *reduce* polling, never spam
scrape/score runs on demand. See domain/poll_skip.py.

POST /poll is a separate ops escape hatch, gated by a static Bearer token
(not a user session) — see manual_poll's docstring.
"""
import logging
import secrets
from datetime import date

from fastapi import APIRouter, BackgroundTasks, Header, HTTPException, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

from ... import application
from ...container import config, wiring
from ._auth import require_user
from ._poll_guard import _guarded_engagement_nudges, _guarded_poll

router = APIRouter()
log = logging.getLogger("jobwatch.presentation.poll_routes")

WEBHOOK_TOKEN = config.WEBHOOK_TOKEN
POLL_OPS_TOKEN = config.POLL_OPS_TOKEN


@router.post("/poll/skip/current", response_class=PlainTextResponse)
def poll_skip_current(request: Request):
    user = require_user(request)
    until = wiring.skip_poll.execute(user["id"], "current")
    return until or "skipped"


@router.post("/poll/skip/next", response_class=PlainTextResponse)
def poll_skip_next(request: Request):
    user = require_user(request)
    until = wiring.skip_poll.execute(user["id"], "next")
    return until or "skipped"


@router.post("/poll/skip/until", response_class=PlainTextResponse)
def poll_skip_until(request: Request, until: str):
    """until is an ISO calendar date (YYYY-MM-DD); polling resumes at its
    local midnight. Query param, not a body, so the dashboard can POST it as
    /poll/skip/until?until=2026-08-01."""
    user = require_user(request)
    try:
        d = date.fromisoformat(until)
    except ValueError:
        raise HTTPException(422, "until must be an ISO date (YYYY-MM-DD)")
    if d <= date.today():
        raise HTTPException(422, "until must be a future date")
    iso = wiring.skip_poll.execute(user["id"], "until", until_date=d)
    return iso or "skipped"


@router.post("/poll/pause", response_class=PlainTextResponse)
def poll_pause(request: Request):
    """Stop scheduled polling indefinitely, until POST /poll/resume."""
    user = require_user(request)
    wiring.skip_poll.execute(user["id"], "pause")
    return "paused"


@router.post("/poll/resume", response_class=PlainTextResponse)
def poll_resume(request: Request):
    """Cancel any active skip or pause and resume scheduled polling now."""
    user = require_user(request)
    wiring.skip_poll.execute(user["id"], "clear")
    return "resumed"


@router.post("/poll", response_class=PlainTextResponse)
def manual_poll(background: BackgroundTasks, authorization: str | None = Header(None)):
    """Ops escape hatch: curl -X POST -H 'Authorization: Bearer <POLL_OPS_TOKEN>' /poll

    Prefers POLL_OPS_TOKEN (ops-only); falls back to WEBHOOK_TOKEN (the
    invite code) when POLL_OPS_TOKEN is unset, so existing deployments keep
    working through the transition — see config.POLL_OPS_TOKEN's docstring.
    """
    token = POLL_OPS_TOKEN or WEBHOOK_TOKEN
    expected = f"Bearer {token}"
    if not token or not authorization or \
            not secrets.compare_digest(authorization, expected):
        raise HTTPException(401, "unauthorized")
    if not POLL_OPS_TOKEN:
        log.warning("POST /poll authorized via legacy WEBHOOK_TOKEN; "
                   "set POLL_OPS_TOKEN")
    background.add_task(_guarded_poll)
    return "poll started"


# ---------------------------------------------------------------- waitlist ops
#
# Lives here (rather than a new ops_routes.py) because this router already
# owns the ops-Bearer-token pattern and is registered in app.py; move both
# ops endpoints out together if/when an admin UI replaces them. Unlike
# POST /poll above, there is deliberately NO legacy WEBHOOK_TOKEN fallback:
# this endpoint is new, so it never had deployments to transition.

class WaitlistInviteBody(BaseModel):
    email: str


@router.post("/ops/waitlist/invite")
def ops_waitlist_invite(body: WaitlistInviteBody,
                        authorization: str | None = Header(None)):
    """Ops escape hatch until an admin UI exists:
    curl -X POST -H 'Authorization: Bearer <POLL_OPS_TOKEN>' \
         -H 'Content-Type: application/json' -d '{"email": "..."}' \
         /ops/waitlist/invite
    """
    expected = f"Bearer {POLL_OPS_TOKEN}"
    if not POLL_OPS_TOKEN or not authorization or \
            not secrets.compare_digest(authorization, expected):
        raise HTTPException(401, "unauthorized")
    result = wiring.invite_from_waitlist.execute(
        application.InviteFromWaitlistCommand(email=body.email))
    if not result.ok:
        raise HTTPException(404 if result.reason == "not_found" else 502,
                            result.reason)
    return {"ok": True, "email": result.email}


@router.post("/ops/engagement-nudges", response_class=PlainTextResponse)
def ops_engagement_nudges(background: BackgroundTasks,
                          authorization: str | None = Header(None)):
    """Manual trigger for the daily engagement-nudge sweep (application/
    send_engagement_nudges.py), for testing without waiting for
    ENGAGEMENT_NUDGE_HOUR_UTC:
    curl -X POST -H 'Authorization: Bearer <POLL_OPS_TOKEN>' /ops/engagement-nudges
    """
    expected = f"Bearer {POLL_OPS_TOKEN}"
    if not POLL_OPS_TOKEN or not authorization or \
            not secrets.compare_digest(authorization, expected):
        raise HTTPException(401, "unauthorized")
    background.add_task(_guarded_engagement_nudges)
    return "engagement nudges started"
