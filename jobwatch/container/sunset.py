"""Shutdown state derived from config.SUNSET_DATE.

Two phases, both off when SUNSET_DATE is unset (the default):
  closing - the date is set: signups, waitlist and checkout are closed, and
            every page announces the date. Existing users keep full service.
  ended   - the date has passed (UTC): polling and AI features stop too. Users
            can still sign in to export their data or delete their account.

Read live at call time, so a long-running worker crosses the date without a
restart.
"""
from datetime import datetime, timezone

from . import config

# Pages and endpoints that only make sense while accepting new customers.
_CLOSED_PATHS = frozenset({"/signup", "/waitlist", "/pricing",
                           "/billing/checkout", "/billing/change"})
# Writes that must keep working after the end date.
_ALWAYS_ALLOWED = ("/login", "/logout", "/forgot", "/reset", "/confirm",
                   "/resend-confirmation", "/api/account/", "/api/feedback",
                   "/billing/", "/admin")


def closing() -> bool:
    return config.SUNSET_DATE is not None


def ended() -> bool:
    return (config.SUNSET_DATE is not None
            and datetime.now(timezone.utc).date() > config.SUNSET_DATE)


def date_text() -> str:
    d = config.SUNSET_DATE
    return f"{d:%B} {d.day}, {d.year}" if d else ""


def blocks(method: str, path: str) -> bool:
    """Whether the current phase refuses this request."""
    if not closing():
        return False
    if path in _CLOSED_PATHS:
        return True
    return (ended() and method not in ("GET", "HEAD", "OPTIONS")
            and not path.startswith(_ALWAYS_ALLOWED))
