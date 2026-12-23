"""Unit tests for domain/poll_schedule.py — the per-user cadence policy.

Pure functions, no DB: assert the "few jobs/poll -> poll more often, capped;
many jobs/poll -> floor" behavior the feature spec calls for.
"""
from jobwatch.domain.entities import Search
from jobwatch.domain.poll_schedule import interval_minutes, polls_per_day

TARGET = 200
MIN_PD = 2
MAX_PD = 12
CAP = 250


def _pd(searches):
    return polls_per_day(searches, TARGET, MIN_PD, MAX_PD, CAP)


def test_light_search_hits_the_max_cap():
    # 1 term x 15 results = 15/poll; ceil(200/15)=14 -> capped at 12/day
    assert _pd([Search("dev", results_wanted=15)]) == MAX_PD


def test_moderate_search_scales_between():
    # 2 terms x 20 = 40/poll; ceil(200/40)=5
    searches = [Search("a", results_wanted=20), Search("b", results_wanted=20)]
    assert _pd(searches) == 5


def test_heavy_search_falls_to_floor():
    # 1 term x 250 = 250/poll; ceil(200/250)=1 -> floored at 2/day
    assert _pd([Search("a", results_wanted=250)]) == MIN_PD


def test_sum_over_cap_still_floors():
    # 3 terms x 100 = 300 requested, bounded by CAP=250/poll -> still floor
    searches = [Search(str(i), results_wanted=100) for i in range(3)]
    assert _pd(searches) == MIN_PD


def test_no_searches_does_not_divide_by_zero():
    assert _pd([]) == MAX_PD  # per_poll floored at 1 -> want huge -> capped


def test_interval_is_1440_over_polls_per_day():
    assert interval_minutes([Search("a", results_wanted=250)],
                            TARGET, MIN_PD, MAX_PD, CAP) == 1440 // MIN_PD  # 720
    assert interval_minutes([Search("a", results_wanted=15)],
                            TARGET, MIN_PD, MAX_PD, CAP) == 1440 // MAX_PD  # 120
