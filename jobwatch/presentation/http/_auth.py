"""Session resolution, action-token resolution, and per-IP rate limiting.

Split out of the old jobwatch/auth.py facade: these are presentation-layer
concerns (HTTP cookies, per-request auth, per-IP counters), not application
logic — they resolve *who is making this request*, not a business
operation. Session/email-token persistence goes through wiring's
SqliteSessionRepo/SqliteUserRepo; raw-token generation + hashing is the
pure application/_security.py helpers (reused here, not duplicated — those
same helpers back LogIn/SignUp/ConfirmEmail/etc., so a session created here
and one created by a use case are indistinguishable).

Earns its own module rather than folding into _shared.py: _shared.py is a
handful of tiny route-glue one-liners, while this is a self-contained
concern (its own module state — _hits — and its own test fixture, the
autouse _reset_rate_limits in tests/conftest.py) that several routers need
independently. auth.create_session/new_email_token/consume_email_token/
check_invite from the old facade aren't here — grep confirmed every
existing call site already goes through the application auth use cases
(SignUp, LogIn, ConfirmEmail, ResetPassword, ...), which call
application/_security.py directly with their own injected repos; those
auth.py functions had no live callers left.
"""
import secrets
import time
from collections import defaultdict, deque

import sentry_sdk
from fastapi import HTTPException, Request

from ...application._security import sha256 as _sha256
from ...container import config, wiring
from ...domain.errors import NotAuthenticated

SESSION_TTL_DAYS = config.SESSION_TTL_DAYS
SESSION_COOKIE = "jw_session"


def session_user(request: Request) -> dict | None:
    raw = request.cookies.get(SESSION_COOKIE, "")
    if not raw:
        return None
    user = wiring.sessions.get_session_user(_sha256(raw))
    if user is None:
        return None
    # Tag any error raised later in this request with the acting user's id
    # (never email — PII stays out of Sentry, see app.py's scrubber). This is
    # the one chokepoint every authenticated route resolves through, so it
    # covers them all. No-op when Sentry is uninitialized.
    sentry_sdk.set_user({"id": user.id})
    return user.__dict__


def require_user(request: Request) -> dict:
    user = session_user(request)
    if not user:
        raise NotAuthenticated()
    return user


def require_admin(request: Request) -> dict:
    """Same as require_user, plus an is_admin check for the /admin panel.

    A non-admin (but logged-in) request gets a plain 404, not a 403: a 403
    confirms to a curious/malicious logged-in user that /admin exists and
    they're just not allowed in, which is itself information worth not
    handing out. 404 makes /admin indistinguishable from a route that was
    never registered. An anonymous request still gets require_user's usual
    NotAuthenticated handling (redirect to /login for HTML routes, 401 for
    API-shaped paths — see app.py's exception handler) since there's
    nothing to hide from someone who isn't logged in at all."""
    user = require_user(request)
    if not user.get("is_admin"):
        raise HTTPException(404)
    return user


def user_for_action_token(raw: str) -> dict | None:
    user_id, _, secret = raw.partition(".")
    if not user_id or not secret:
        return None
    user = wiring.users.get_user(user_id)
    if not user or not user.is_active:
        return None
    if not secrets.compare_digest(raw, user.action_token):
        return None
    return user.__dict__


# ---------------------------------------------------------------- rate limit

_hits: dict[str, deque] = defaultdict(deque)
RATE_LIMIT = 10          # requests
RATE_WINDOW = 60.0       # seconds


def rate_limited(request: Request, bucket: str) -> bool:
    """True if this client should be rejected. In-memory; single process."""
    key = f"{bucket}:{request.client.host if request.client else '?'}"
    now = time.monotonic()
    q = _hits[key]
    while q and now - q[0] > RATE_WINDOW:
        q.popleft()
    if len(q) >= RATE_LIMIT:
        return True
    q.append(now)
    return False
