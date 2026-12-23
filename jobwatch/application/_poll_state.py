"""Process-wide poll-cycle state, shared by every poll use case.

Moved verbatim (in spirit) from poller.py's former module-level globals
(CYCLE, STATUS, IDLE_USER_STATUS, _USER_LOCKS/_USER_LOCKS_GUARD). This is
deliberately NOT owned by any single use case: the per-user lock table
enforces a process-wide invariant ("at most one poll pipeline running for
this user at a time" — a scheduled cycle and a "run now" click, or two rapid
"run now" clicks, must never scrape/score the same user concurrently), and
CYCLE/STATUS are the one shared "is a cycle running / how far did each
user get" record that every request handler (GET /status) and every poll
use case (PollUser, RunPollCycle, PollUserNow) needs to see the same copy
of. Splitting this per-use-case instance would let two use cases believe
two different runs of the same user are safe to overlap, which is exactly
the bug the original module-level lock dict existed to prevent.

Private (leading underscore) — only poll_user.py, run_poll_cycle.py,
poll_user_now.py, and get_status.py import this, and only within
jobwatch/application/.
"""
import threading
from datetime import datetime

# Cycle-level state: is a poll cycle running at all, process-wide. No PII —
# safe to share across every user's dashboard.
CYCLE = {
    "state": "idle",        # idle | running
    "started": None,        # ISO timestamps
    "finished": None,
    "error": None,           # rare: cycle blew up before any user was identified
}

# Per-user progress, read by GET /status and filtered there to the
# requesting user — never expose another user's phase/counts/error. Keyed
# by user_id, matching the per-user-scoping convention used throughout the
# repos.
IDLE_USER_STATUS = {
    "phase": "",            # human-readable current step
    "running": False,       # this user's own pipeline is active right now
    "new_jobs": 0,
    "scored": 0,
    "notified": 0,
    "deferred": 0,           # scoring-queue jobs over the per-poll cap
    "deferred_searches": 0,  # searches the per-poll cap pushed to next poll
    "error": None,
}
STATUS: dict[str, dict] = {}

# One lock per user so a scheduled cycle and a user's "run now" (or two
# rapid "run now" clicks) never scrape/score the same user concurrently.
_USER_LOCKS: dict[str, threading.Lock] = {}
_USER_LOCKS_GUARD = threading.Lock()


def user_lock(user_id: str) -> threading.Lock:
    with _USER_LOCKS_GUARD:
        return _USER_LOCKS.setdefault(user_id, threading.Lock())


def user_status(user_id: str) -> dict:
    """Get (creating if absent) this user's status dict."""
    return STATUS.setdefault(user_id, dict(IDLE_USER_STATUS))


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")
