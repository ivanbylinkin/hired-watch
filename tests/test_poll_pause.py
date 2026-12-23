"""Pause = an open-ended skip: SkipPoll("pause") stores the PAUSED_UNTIL
sentinel, the same is_skipped gate drops the user from cycles, and only
SkipPoll("clear") (POST /poll/resume) lifts it."""
from datetime import datetime, timedelta

from jobwatch.application.get_status import GetStatus
from jobwatch.application.skip_poll import SkipPoll
from jobwatch.domain import poll_skip
from jobwatch.domain.entities import Profile


class FakeProfiles:
    def __init__(self):
        self.skip_until = None

    def get_profile(self, user_id):
        return Profile(user_id=user_id,
                       searches_json='[{"search_term": "x", "results_wanted": 15}]')

    def set_poll_skip_until(self, user_id, iso_ts):
        self.skip_until = iso_ts

    def get_poll_skip_until(self, user_id):
        return self.skip_until


class FakePollState:
    def get_cycle_state(self):
        return {}

    def get_kv(self, key):
        return None


def test_pause_is_skipped_far_into_the_future():
    iso = poll_skip.pause().isoformat(timespec="seconds")
    assert poll_skip.is_paused(iso)
    assert poll_skip.is_skipped(iso, datetime.now() + timedelta(days=365 * 50))


def test_dated_skip_is_not_a_pause():
    later = (datetime.now() + timedelta(days=3)).isoformat(timespec="seconds")
    assert not poll_skip.is_paused(later)
    assert not poll_skip.is_paused(None)
    assert not poll_skip.is_paused("garbage")


def test_skip_poll_pause_then_resume():
    profiles = FakeProfiles()
    uc = SkipPoll(profiles, jobs_per_poll_cap=250)
    uc.execute("u1", "pause")
    assert poll_skip.is_paused(profiles.skip_until)
    uc.execute("u1", "clear")
    assert profiles.skip_until is None


def test_status_reports_paused():
    profiles = FakeProfiles()
    status = GetStatus(profiles, FakePollState(), jobs_per_poll_cap=250)
    assert status.execute("u1")["paused"] is False
    SkipPoll(profiles, jobs_per_poll_cap=250).execute("u1", "pause")
    out = status.execute("u1")
    assert out["skipping"] is True
    assert out["paused"] is True


def test_admin_next_poll_shows_paused():
    from jobwatch.presentation.html.admin_ui import _next_poll_str
    iso = poll_skip.PAUSED_UNTIL.isoformat(timespec="seconds")
    assert _next_poll_str("2026-01-01T00:00:00", 120, iso) == "paused by user"
