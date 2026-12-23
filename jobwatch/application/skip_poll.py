"""POST /poll/skip/* and /poll/pause: the user's polling controls. Sets (or
clears) profiles.poll_skip_until so scheduled cycles drop them until it lapses,
then auto-resume.

Five modes, all reduced to one resume timestamp:
  current -> skip the current/imminent poll (~one of the user's intervals)
  next    -> skip the current and the next poll (~two intervals)
  until   -> skip until the start of a chosen calendar date
  pause   -> skip indefinitely (poll_skip.PAUSED_UNTIL) until the user resumes
  clear   -> cancel any active skip and resume now

"current"/"next" need the user's own cadence, so this use case owns the same
poll_schedule inputs GetStatus/RunPollCycle do. See domain/poll_skip.py.
"""
from datetime import date, datetime

from ..domain import poll_schedule, poll_skip
from ..domain.repositories import ProfileRepo
from .get_entitlement import GetEntitlement
from .poll_cadence import poll_bounds


class SkipPoll:
    def __init__(self, profiles: ProfileRepo, jobs_per_poll_cap: int,
                 target_jobs_per_day: int = 200, min_polls_per_day: int = 2,
                 max_polls_per_day: int = 12,
                 get_entitlement: GetEntitlement | None = None):
        self._profiles = profiles
        self._jobs_per_poll_cap = jobs_per_poll_cap
        self._target = target_jobs_per_day
        self._min_per_day = min_polls_per_day
        self._max_per_day = max_polls_per_day
        self._get_entitlement = get_entitlement

    def execute(self, user_id: str, mode: str,
                until_date: date | None = None) -> str | None:
        """Returns the ISO resume time set (None for clear). Raises ValueError
        on an unknown mode or a missing date for 'until'."""
        if mode == "clear":
            self._profiles.set_poll_skip_until(user_id, None)
            return None
        if mode == "until":
            if until_date is None:
                raise ValueError("until mode requires a date")
            target = poll_skip.skip_until_date(until_date)
        elif mode == "pause":
            target = poll_skip.pause()
        elif mode in ("current", "next"):
            prof = self._profiles.get_profile(user_id)
            searches = prof.searches() if prof else []
            min_per_day, max_per_day = poll_bounds(
                self._get_entitlement, user_id, self._min_per_day, self._max_per_day)
            interval = poll_schedule.interval_minutes(
                searches, self._target, min_per_day, max_per_day,
                self._jobs_per_poll_cap)
            fn = poll_skip.skip_current if mode == "current" else poll_skip.skip_next
            target = fn(datetime.now(), interval)
        else:
            raise ValueError(f"unknown skip mode: {mode!r}")
        iso = target.isoformat(timespec="seconds")
        self._profiles.set_poll_skip_until(user_id, iso)
        return iso
