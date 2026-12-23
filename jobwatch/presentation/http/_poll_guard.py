"""Process-wide guards around the scheduled jobs: only one poll cycle runs
at a time, only one digest run, only one weekly-signups run.

Used by app.py's startup hook (wires _guarded_poll onto the APScheduler
interval job, _guarded_digest onto the daily digest cron, and
_guarded_weekly_signups onto the weekly signups cron) and
poll_routes.py's POST /poll Bearer-token ops hatch
(background.add_task(_guarded_poll)).
"""
import logging
import threading

import sentry_sdk

from ...container import sunset, wiring

log = logging.getLogger("jobwatch.app")

_poll_lock = threading.Lock()


def _guarded_poll():
    if sunset.ended():
        log.info("service is shutting down, skipping")
        return
    if not _poll_lock.acquire(blocking=False):
        log.info("poll already running, skipping")
        return
    try:
        wiring.run_poll_cycle.execute()
    except Exception as e:
        # RunPollCycle already catches per-user and per-cycle failures
        # internally (logging + persisting cycle error state) — this is a
        # last-resort net for anything that escapes that, e.g. a lock/state
        # bug in the guard itself. sentry_sdk no-ops when uninitialized.
        log.exception("poll cycle crashed outside RunPollCycle's own guard")
        sentry_sdk.capture_exception(e)
    finally:
        _poll_lock.release()


_digest_lock = threading.Lock()


def _guarded_digest():
    if sunset.ended():
        log.info("service is shutting down, skipping")
        return
    if not _digest_lock.acquire(blocking=False):
        log.info("digest already running, skipping")
        return
    try:
        wiring.send_daily_digests.execute()
    except Exception as e:
        # SendDailyDigests already catches per-user failures internally —
        # this is the last-resort net for anything that escapes (e.g. the
        # user listing itself failing). sentry_sdk no-ops when uninitialized.
        log.exception("digest run crashed outside SendDailyDigests' own guard")
        sentry_sdk.capture_exception(e)
    finally:
        _digest_lock.release()


_weekly_signups_lock = threading.Lock()


def _guarded_weekly_signups():
    if not _weekly_signups_lock.acquire(blocking=False):
        log.info("weekly signups email already running, skipping")
        return
    try:
        wiring.send_weekly_signup_digest.execute()
    except Exception as e:
        # SendWeeklySignupDigest already catches per-admin send failures
        # internally — last-resort net for anything that escapes (e.g. the
        # user/waitlist listing itself failing). sentry_sdk no-ops when
        # uninitialized.
        log.exception("weekly signups email crashed outside its own guard")
        sentry_sdk.capture_exception(e)
    finally:
        _weekly_signups_lock.release()


_engagement_nudges_lock = threading.Lock()


def _guarded_engagement_nudges():
    if sunset.closing():
        log.info("service is shutting down, skipping")
        return
    if not _engagement_nudges_lock.acquire(blocking=False):
        log.info("engagement nudges already running, skipping")
        return
    try:
        wiring.send_engagement_nudges.execute()
    except Exception as e:
        # SendEngagementNudges already catches per-item send failures
        # internally — last-resort net for anything that escapes (e.g. the
        # user/waitlist listing itself failing). sentry_sdk no-ops when
        # uninitialized.
        log.exception("engagement nudges crashed outside its own guard")
        sentry_sdk.capture_exception(e)
    finally:
        _engagement_nudges_lock.release()


_waitlist_nudges_lock = threading.Lock()


def _guarded_waitlist_nudges():
    """Waitlist-only half of the sweep — the /admin panel's "Send waitlist
    nudges now" button, run independently of the onboarding half so an
    admin can trigger (or watch) one audience without the other."""
    if sunset.closing():
        log.info("service is shutting down, skipping")
        return
    if not _waitlist_nudges_lock.acquire(blocking=False):
        log.info("waitlist nudges already running, skipping")
        return
    try:
        wiring.send_engagement_nudges.execute_waitlist()
    except Exception as e:
        log.exception("waitlist nudges crashed outside its own guard")
        sentry_sdk.capture_exception(e)
    finally:
        _waitlist_nudges_lock.release()


_onboarding_nudges_lock = threading.Lock()


def _guarded_onboarding_nudges():
    """Onboarding-only half of the sweep — the /admin panel's "Send
    onboarding nudges now" button."""
    if sunset.closing():
        log.info("service is shutting down, skipping")
        return
    if not _onboarding_nudges_lock.acquire(blocking=False):
        log.info("onboarding nudges already running, skipping")
        return
    try:
        wiring.send_engagement_nudges.execute_onboarding()
    except Exception as e:
        log.exception("onboarding nudges crashed outside its own guard")
        sentry_sdk.capture_exception(e)
    finally:
        _onboarding_nudges_lock.release()


_announce_lock = threading.Lock()


def _guarded_announce(title: str, body: str):
    """One-off all-users broadcast (end-of-beta notice), fired from the admin
    panel via BackgroundTasks. Single-run guard so a double-submit can't send
    everyone two copies."""
    if not _announce_lock.acquire(blocking=False):
        log.info("announcement already running, skipping")
        return
    try:
        cta = {"cta_label": "Export your data"} if sunset.closing() else {}
        wiring.notify_all_users.execute(title, body, **cta)
    except Exception as e:
        # NotifyAllUsers catches per-user failures internally — last-resort net
        # for anything that escapes (e.g. the user listing failing).
        log.exception("announcement crashed outside NotifyAllUsers' own guard")
        sentry_sdk.capture_exception(e)
    finally:
        _announce_lock.release()
