"""APScheduler wiring for the periodic poll cycle and the daily digest.

Moved out of app.py's startup handler: scheduler creation, interval/cron job
registration, the JOBWATCH_DISABLE_SCHEDULER guard, and the poll-resume-on-
boot check. The process-wide _poll_lock/_guarded_poll stay in app.py (a
poller concern, not scheduler wiring) — this module just takes the guarded
callables and wires them onto a BackgroundScheduler.
"""
import logging
from datetime import datetime, timedelta

from apscheduler.schedulers.background import BackgroundScheduler

from ..container import config
from .sqlite.poll_state import get_cycle_state
from .sqlite.sessions import prune_expired

log = logging.getLogger("jobwatch.app")

POLL_MINUTES = config.POLL_MINUTES
DIGEST_HOUR_UTC = config.DIGEST_HOUR_UTC
WEEKLY_SIGNUPS_HOUR_UTC = config.WEEKLY_SIGNUPS_HOUR_UTC
ENGAGEMENT_NUDGE_HOUR_UTC = config.ENGAGEMENT_NUDGE_HOUR_UTC

# Never let a first fire land in the past — APScheduler would treat it as a
# misfire and (with the default 1s grace) SKIP it, pushing the next run a full
# interval out. A few seconds in the future lets the container settle and still
# polls "immediately" for practical purposes.
_MIN_FIRST_DELAY = timedelta(seconds=10)


def _first_poll_fire(prev: dict, minutes: int, now: datetime) -> datetime:
    """When the poll job should first fire after this (re)start.

    Anchored to when the LAST cycle finished, not to process start, so a
    restart doesn't reset the cadence — the bug where a worker that redeploys
    more often than POLL_MINUTES never polls at all, because every clean start
    scheduled the first fire a full interval out. Overdue (or interrupted, or
    never-run) -> fire almost immediately; recently finished -> wait out the
    remainder of the interval from that finish.
    """
    soon = now + _MIN_FIRST_DELAY
    if prev.get("state") == "running":
        # Process died mid-cycle (e.g. a deploy) — resume right away.
        return soon
    finished = prev.get("finished")
    if not finished:
        return soon  # never completed a cycle -> poll soon
    try:
        due = datetime.fromisoformat(finished) + timedelta(minutes=minutes)
    except (ValueError, TypeError):
        return soon  # unparseable stamp -> don't starve; poll soon
    return max(due, soon)


def start(guarded_poll_fn, guarded_digest_fn=None,
          guarded_weekly_signups_fn=None,
          guarded_engagement_nudges_fn=None) -> BackgroundScheduler | None:
    """Wire up and start the background poll scheduler, unless
    JOBWATCH_DISABLE_SCHEDULER is set (the early return below covers every
    job registered here, the digest cron included). Returns the scheduler
    (kept around by the caller only if it wants to; nothing here needs it
    after start) or None if the scheduler was skipped."""
    if config.DISABLE_SCHEDULER:
        log.info("JOBWATCH_DISABLE_SCHEDULER set — skipping APScheduler start")
        return None
    # Enforce the config.py invariant: the base tick must be <= the finest
    # per-user cadence (1440 / POLL_MAX_PER_DAY). If it's coarser, the tick —
    # not the per-user schedule — is the real cap: a user "due" every
    # 1440/POLL_MAX_PER_DAY minutes still only gets checked once per tick, so
    # the panel advertises a cadence nobody can actually get. Silent before;
    # this makes the misconfig loud at boot (the POLL_MINUTES=720 vs 12/day
    # stall that hid for hours).
    finest = 1440 // max(1, config.POLL_MAX_PER_DAY)
    if POLL_MINUTES > finest:
        log.error(
            "POLL_MINUTES=%d exceeds the finest cadence POLL_MAX_PER_DAY=%d "
            "allows (%d min). Users are effectively capped at one poll per "
            "%d min, not the advertised %d/day — set POLL_MINUTES<=%d.",
            POLL_MINUTES, config.POLL_MAX_PER_DAY, finest, POLL_MINUTES,
            config.POLL_MAX_PER_DAY, finest)
    scheduler = BackgroundScheduler()
    # First fire is anchored to the last cycle's finish (see _first_poll_fire),
    # NOT process start, so a worker that redeploys more often than POLL_MINUTES
    # still polls instead of forever resetting a "start + interval" timer.
    # coalesce + a generous misfire grace mean a briefly-busy or just-restarted
    # scheduler runs the missed fire once rather than dropping it silently.
    # (Passing next_run_time=None would PAUSE the job — a real datetime does
    # not; that earlier footgun is why the value is computed explicitly here.)
    first_fire = _first_poll_fire(get_cycle_state(), POLL_MINUTES, datetime.now())
    log.info("first poll fire scheduled for %s", first_fire.isoformat(timespec="seconds"))
    scheduler.add_job(guarded_poll_fn, "interval", minutes=POLL_MINUTES,
                      next_run_time=first_fire, coalesce=True,
                      misfire_grace_time=3600)
    scheduler.add_job(prune_expired, "interval", hours=24)
    if guarded_digest_fn is not None and DIGEST_HOUR_UTC >= 0:
        # Daily email digest of new matches (application/
        # send_daily_digests.py). DIGEST_HOUR_UTC=-1 turns the job off;
        # BackgroundScheduler defaults to UTC unless a timezone is
        # configured, so "hour" here is a UTC hour.
        scheduler.add_job(guarded_digest_fn, "cron", hour=DIGEST_HOUR_UTC,
                          minute=0, timezone="UTC")
    if guarded_weekly_signups_fn is not None and WEEKLY_SIGNUPS_HOUR_UTC >= 0:
        # Weekly operator email of new beta signups (application/
        # send_weekly_signup_digest.py). Every Monday.
        # WEEKLY_SIGNUPS_HOUR_UTC=-1 turns the job off, same convention as
        # DIGEST_HOUR_UTC.
        scheduler.add_job(guarded_weekly_signups_fn, "cron",
                          day_of_week="mon", hour=WEEKLY_SIGNUPS_HOUR_UTC,
                          minute=0, timezone="UTC")
    if guarded_engagement_nudges_fn is not None and ENGAGEMENT_NUDGE_HOUR_UTC >= 0:
        # Daily engagement-nudge sweep: waitlist invitees who never signed
        # up, and signed-up users stuck before criteria/searches are set
        # (application/send_engagement_nudges.py). ENGAGEMENT_NUDGE_HOUR_UTC=-1
        # turns the job off, same convention as DIGEST_HOUR_UTC.
        scheduler.add_job(guarded_engagement_nudges_fn, "cron",
                          hour=ENGAGEMENT_NUDGE_HOUR_UTC, minute=0,
                          timezone="UTC")
    scheduler.start()
    return scheduler
