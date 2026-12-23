"""_first_poll_fire: the first-fire time for the poll job must be anchored to
the last cycle's finish, not to process start — otherwise a worker that
redeploys more often than POLL_MINUTES resets a "start + interval" timer every
boot and never actually polls (the real prod stall this fixed).
"""
from datetime import datetime, timedelta

from jobwatch.infrastructure.apscheduler_runner import _MIN_FIRST_DELAY, _first_poll_fire

NOW = datetime(2026, 7, 13, 5, 40, 0)
INTERVAL = 120


def test_overdue_cycle_fires_almost_immediately():
    # Last cycle finished 5h ago, interval 2h -> long overdue -> fire soon, and
    # never in the past (a past next_run_time would misfire-skip a full interval).
    prev = {"state": "idle", "finished": "2026-07-13T00:15:00"}
    assert _first_poll_fire(prev, INTERVAL, NOW) == NOW + _MIN_FIRST_DELAY


def test_recent_cycle_waits_out_remaining_interval():
    # Finished 30m ago, interval 120m -> next fire 90m after now.
    prev = {"state": "idle", "finished": "2026-07-13T05:10:00"}
    assert _first_poll_fire(prev, INTERVAL, NOW) == datetime(2026, 7, 13, 7, 10, 0)


def test_interrupted_cycle_resumes_soon():
    prev = {"state": "running", "started": "2026-07-13T05:39:00", "finished": None}
    assert _first_poll_fire(prev, INTERVAL, NOW) == NOW + _MIN_FIRST_DELAY


def test_never_run_fires_soon():
    assert _first_poll_fire({}, INTERVAL, NOW) == NOW + _MIN_FIRST_DELAY


def test_unparseable_finished_fires_soon_not_starves():
    prev = {"state": "idle", "finished": "not-a-timestamp"}
    assert _first_poll_fire(prev, INTERVAL, NOW) == NOW + _MIN_FIRST_DELAY


def test_first_fire_never_in_the_past():
    # Any anchor in the past collapses to now + the small delay, never < now.
    prev = {"state": "idle", "finished": "2020-01-01T00:00:00"}
    assert _first_poll_fire(prev, INTERVAL, NOW) >= NOW
