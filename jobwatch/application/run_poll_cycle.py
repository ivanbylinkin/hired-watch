"""One poll cycle: list pollable profiles, run PollUser for each concurrently.
From poller.py's former poll_once/_poll_body."""
import concurrent.futures
import logging
from datetime import datetime

from ..domain import poll_schedule
from ..domain.repositories import PollStateRepo, ProfileRepo
from . import _poll_state as ps
from .get_entitlement import GetEntitlement
from .poll_cadence import poll_bounds
from .poll_user import PollUser

log = logging.getLogger("jobwatch.application.run_poll_cycle")


class RunPollCycle:
    def __init__(self, profiles: ProfileRepo, poll_state: PollStateRepo,
                poll_user: PollUser, poll_concurrency: int,
                target_jobs_per_day: int = 200, min_polls_per_day: int = 2,
                max_polls_per_day: int = 12, jobs_per_poll_cap: int = 250,
                get_entitlement: GetEntitlement | None = None):
        self._profiles = profiles
        self._poll_state = poll_state
        self._poll_user = poll_user
        # Per-tier polling cadence: when given, the user's own poll floor/
        # ceiling (entitlement limits) override the global defaults below.
        self._get_entitlement = get_entitlement
        # Per-user cadence policy (domain/poll_schedule.py). Defaults keep the
        # legacy "poll everyone every cycle" behaviour tests rely on close
        # enough — but the due-gate only ever *skips* users, never adds work,
        # so a fresh DB (last_poll_at NULL) still polls everyone the first
        # cycle regardless of these numbers.
        self._target = target_jobs_per_day
        self._min_per_day = min_polls_per_day
        self._max_per_day = max_polls_per_day
        self._jobs_per_poll_cap = jobs_per_poll_cap
        # How many users' poll pipelines (scrape+score+notify) run
        # concurrently. Real safety against overwhelming job boards / the
        # shared LLM key comes from scrape's own scrape concurrency limit
        # and the scoring gateway's shared-key rate limiter, not this number
        # — it's freely raisable without re-deriving that analysis.
        self._poll_concurrency = poll_concurrency

    def execute(self) -> None:
        # If the last cycle never reached the finally below (process died
        # mid-cycle, e.g. a deploy), persisted state is still "running" —
        # resume from the persisted per-user counts instead of restarting at
        # zero. A clean previous exit (or first-ever boot) leaves state
        # "idle"/empty, so this is a genuinely fresh cycle and counters
        # reset as before.
        prev = self._poll_state.get_cycle_state()
        resuming = prev.get("state") == "running"
        ps.CYCLE.update(state="running",
                       started=prev["started"] if resuming else ps.now(),
                       finished=ps.CYCLE["finished"], error=None)
        self._poll_state.set_cycle_state(ps.CYCLE)
        if resuming:
            ps.STATUS.update(self._poll_state.load_all_user_status())
        else:
            # Clear last cycle's leftover numbers so a user waiting their
            # turn doesn't see stale phase/counts while CYCLE.state ==
            # "running".
            for uid in list(ps.STATUS):
                ps.STATUS[uid] = dict(ps.IDLE_USER_STATUS)
            self._poll_state.reset_all_user_status()
        try:
            self._poll_body()
            ps.CYCLE.update(state="idle", finished=ps.now())
        except Exception as e:
            log.exception("poll cycle failed")
            ps.CYCLE.update(state="idle", finished=ps.now(), error=str(e)[:300])
        finally:
            self._poll_state.set_cycle_state(ps.CYCLE)

    def _is_due(self, prof) -> bool:
        last = prof.last_poll_at
        if not last:
            return True
        try:
            elapsed_min = (datetime.now() - datetime.fromisoformat(last)).total_seconds() / 60
        except (ValueError, TypeError):
            # Unparseable stamp — treat as never polled rather than starve.
            return True
        min_per_day, max_per_day = poll_bounds(
            self._get_entitlement, prof.user_id,
            self._min_per_day, self._max_per_day)
        interval = poll_schedule.interval_minutes(
            prof.searches(), self._target, min_per_day,
            max_per_day, self._jobs_per_poll_cap)
        return elapsed_min >= interval

    def _poll_body(self) -> None:
        profiles = self._profiles.list_pollable_profiles()
        if not profiles:
            log.info("no pollable profiles (confirmed + active + searches set)")
            return
        # Every pollable user is polled regardless of tier — Free is a usable
        # tier now, not a lockout. The per-user monthly evaluation cap
        # (PollUser's score gate, keyed off the entitlement) throttles Free
        # users to 30 scored jobs/month rather than skipping them entirely.
        # Per-user cadence: only poll users whose own interval has elapsed
        # since their last completed poll. Light searches poll more often
        # (down to POLL_MINUTES, the base tick), heavy ones taper to the
        # floor. Never-polled users (last_poll_at NULL) are always due.
        due = [p for p in profiles if self._is_due(p)]
        skipped = len(profiles) - len(due)
        if skipped:
            log.info("cadence gate: polling %d/%d due users (%d not due yet)",
                     len(due), len(profiles), skipped)
        profiles = due
        if not profiles:
            log.info("no users due this cycle")
            return
        with concurrent.futures.ThreadPoolExecutor(
                max_workers=self._poll_concurrency) as ex:
            list(ex.map(self._poll_user.execute, profiles))
