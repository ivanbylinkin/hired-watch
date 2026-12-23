"""GetStatus must read poll progress from the DB (PollStateRepo), not the
in-process ps.CYCLE/ps.STATUS globals. Scheduled polls run in the worker
process and only persist to poll_state; the web process serving /status never
sees them in memory. This is the regression behind "no poll yet" showing while
the admin panel (which reads the DB) shows the same user actively polling.
"""
from jobwatch.application.get_status import GetStatus
from jobwatch.domain.entities import Profile


class FakeProfiles:
    def get_profile(self, user_id):
        return Profile(user_id=user_id,
                       searches_json='[{"search_term": "x", "results_wanted": 15}]')

    def get_poll_skip_until(self, user_id):
        return None


class FakePollState:
    """Stands in for the worker having written progress to the poll_state
    table — GetStatus (web process) must surface it."""
    def __init__(self, cycle=None, statuses=None):
        self._cycle = cycle or {}
        self._statuses = statuses or {}

    def get_cycle_state(self):
        return self._cycle

    def get_kv(self, key):
        return self._statuses.get(key)


def _status(profiles, poll_state):
    return GetStatus(profiles, poll_state, jobs_per_poll_cap=250)


def test_running_status_from_db_is_reported():
    poll_state = FakePollState(
        cycle={"state": "running", "finished": None, "error": None},
        statuses={"status:u1": {"running": True, "phase": "scoring 23/266",
                                "new_jobs": 40, "scored": 23, "notified": 2}})
    out = _status(FakeProfiles(), poll_state).execute("u1")
    assert out["state"] == "running"
    assert out["phase"] == "scoring 23/266"
    assert out["scored"] == 23


def test_idle_user_with_finished_cycle_shows_last_poll():
    poll_state = FakePollState(
        cycle={"state": "idle", "finished": "2026-07-13T05:00:00", "error": None},
        statuses={"status:u1": {"running": False, "new_jobs": 9, "notified": 1}})
    out = _status(FakeProfiles(), poll_state).execute("u1")
    assert out["state"] == "idle"
    assert out["finished"] == "2026-07-13T05:00:00"
    assert out["new_jobs"] == 9


def test_no_status_row_falls_back_to_idle_defaults():
    out = _status(FakeProfiles(), FakePollState()).execute("u1")
    assert out["state"] == "idle"
    assert out["new_jobs"] == 0  # IDLE_USER_STATUS default, no crash


def test_cycle_running_marks_user_running_even_before_their_row():
    # Shared cycle is active but hasn't reached this user yet — still "running"
    # from their view, matching the prior behaviour (now sourced from the DB).
    poll_state = FakePollState(cycle={"state": "running", "finished": None})
    out = _status(FakeProfiles(), poll_state).execute("u1")
    assert out["state"] == "running"
