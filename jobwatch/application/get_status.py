"""GET /status's data assembly. From app.py's former poll_status route body
(HTML/JSON rendering itself stays in the route)."""
from datetime import datetime

from ..domain import poll_schedule, poll_skip
from ..domain.repositories import PollStateRepo, ProfileRepo
from . import _poll_state as ps
from .get_entitlement import GetEntitlement
from .poll_cadence import poll_bounds


class GetStatus:
    def __init__(self, profiles: ProfileRepo, poll_state: PollStateRepo,
                 jobs_per_poll_cap: int,
                 target_jobs_per_day: int = 200, min_polls_per_day: int = 2,
                 max_polls_per_day: int = 12,
                 get_entitlement: GetEntitlement | None = None):
        self._profiles = profiles
        # Read cycle/per-user poll progress from the DB, not the in-process
        # ps.CYCLE/ps.STATUS globals: scheduled polls run in the WORKER process
        # and only ever persist their progress to poll_state, so the web
        # process serving /status never sees them in memory. Reading the DB is
        # how the admin panel already stays correct across the split.
        self._poll_state = poll_state
        self._jobs_per_poll_cap = jobs_per_poll_cap
        self._target = target_jobs_per_day
        self._min_per_day = min_polls_per_day
        self._max_per_day = max_polls_per_day
        self._get_entitlement = get_entitlement

    def execute(self, user_id: str) -> dict:
        cycle = self._poll_state.get_cycle_state() or dict(ps.CYCLE)
        user_status = (self._poll_state.get_kv(f"status:{user_id}")
                       or dict(ps.IDLE_USER_STATUS))
        error = user_status.get("error") or cycle.get("error")
        # "running" from the user's perspective: either the shared cycle is
        # on them, or their own "run now" is in flight.
        state = "running" if (cycle.get("state") == "running"
                              or user_status.get("running")) else "idle"
        # Cadence is per-user now — report this user's own interval, not the
        # global tick, so the dashboard's "polls roughly every N min" is true
        # for them (domain/poll_schedule.py).
        prof = self._profiles.get_profile(user_id)
        searches = prof.searches() if prof else []
        min_per_day, max_per_day = poll_bounds(
            self._get_entitlement, user_id, self._min_per_day, self._max_per_day)
        poll_minutes = poll_schedule.interval_minutes(
            searches, self._target, min_per_day, max_per_day,
            self._jobs_per_poll_cap)
        skip_until = self._profiles.get_poll_skip_until(user_id)
        skipping = poll_skip.is_skipped(skip_until, datetime.now())
        return {**cycle, **user_status, "state": state, "error": error,
               "poll_minutes": poll_minutes,
               "job_cap": self._jobs_per_poll_cap,
               # skipping: inside an active skip window now; skip_until: when
               # scheduled polling resumes (only meaningful while skipping).
               "skipping": skipping,
               # paused: the active skip is the open-ended pause (no resume
               # date to show; only "resume" lifts it).
               "paused": skipping and poll_skip.is_paused(skip_until),
               "skip_until": skip_until if skipping else None}
