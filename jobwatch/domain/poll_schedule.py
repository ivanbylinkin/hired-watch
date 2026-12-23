"""Per-user poll cadence: how often to poll a user so they see roughly
POLL_TARGET_JOBS_PER_DAY jobs/day, floored at POLL_MIN_PER_DAY and capped at
POLL_MAX_PER_DAY polls/day.

Pure functions (no I/O) so the scheduling policy is unit-testable in isolation
from the DB/scheduler. RunPollCycle calls interval_minutes to decide whether a
user is "due" this cycle; GetStatus calls it to show a user their own cadence.

Rationale: a single poll fetches at most jobs_per_poll_cap new jobs (the
round-robin scrape cap, config.JOBS_PER_POLL_CAP), and realistically about
sum(results_wanted) across the user's searches when that sum is under the cap.
So a user requesting few jobs/poll needs more polls/day to approach the target;
a user requesting many already hits it in one poll and sits at the floor.
"""
from .entities import Search


def _per_poll(searches: list[Search], jobs_per_poll_cap: int) -> int:
    """Approx jobs a single poll surfaces for this user: sum of results_wanted
    across their searches, bounded by the per-poll scrape cap. Min 1 so we
    never divide by zero (a user with no/zero-results searches falls to the
    floor cadence, which is what list_pollable_profiles would filter out
    anyway)."""
    requested = sum(s.results_wanted for s in searches)
    return max(1, min(requested, jobs_per_poll_cap))


def polls_per_day(searches: list[Search], target: int, min_per_day: int,
                  max_per_day: int, jobs_per_poll_cap: int) -> int:
    per_poll = _per_poll(searches, jobs_per_poll_cap)
    want = -(-target // per_poll)  # ceil(target / per_poll)
    return max(min_per_day, min(max_per_day, want))


def interval_minutes(searches: list[Search], target: int, min_per_day: int,
                     max_per_day: int, jobs_per_poll_cap: int) -> int:
    """Minutes between polls for this user. 1440 min/day / polls_per_day."""
    return 1440 // polls_per_day(
        searches, target, min_per_day, max_per_day, jobs_per_poll_cap)
