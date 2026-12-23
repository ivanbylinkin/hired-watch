"""Job-source backbone: Adzuna adapter normalization, the multi-source
search_runner merge/isolation/circuit-breaker behavior, and cross-source
fingerprint dedupe (application/poll_user.py + JobRepo.has_recent_fingerprint).

See infrastructure/adzuna_source.py, infrastructure/search_runner.py,
domain/fingerprint.py, container/config.py's JOB_SOURCES/ADZUNA_*/
SCRAPE_BREAKER_* env, and container/wiring.py's source registry.
"""
import time

import pytest
import responses

from jobwatch.application.poll_user import PollUser
from jobwatch.container import config
from jobwatch.domain.entitlements import Entitlement, TIER_PREMIUM


class StubEntitlement:
    """High per-user caps so PollUser's monthly/daily score gates don't
    throttle these dedupe tests (see PollUser's score loop)."""

    def execute(self, user_id):
        return Entitlement(active=True, plan="active", tier=TIER_PREMIUM,
                           limits={"score_month": 100_000, "score": 3000})
from jobwatch.domain import fingerprint as fingerprint_helper
from jobwatch.domain.values import Score
from jobwatch.infrastructure import adzuna_source
from jobwatch.infrastructure.search_runner import JobBoardSearchRunner
from jobwatch.infrastructure.sqlite import poll_state as poll_state_kv
from jobwatch.infrastructure.sqlite.connection import conn
from jobwatch.infrastructure.sqlite.jobs import SqliteJobRepo
from jobwatch.infrastructure.sqlite.poll_state import SqlitePollStateRepo
from jobwatch.infrastructure.sqlite.profiles import SqliteProfileRepo
from jobwatch.infrastructure.sqlite.usage import SqliteUsageRepo

# jobspy_source.scrape_uncached's exact posting-dict key set — every source
# must match this, since search_runner/poll_user/jobs.insert_job treat every
# configured source's output identically.
POSTING_KEYS = {
    "id", "profile", "site", "title", "company", "location", "remote",
    "url", "salary_text", "date_posted", "description",
}

JOB_A = {
    "id": "test:job-a", "site": "test", "title": "Backend Engineer",
    "company": "Acme", "location": "Austin, TX", "remote": 0,
    "url": "https://example.com/a", "salary_text": None,
    "description": "A job.", "date_posted": "2026-07-01",
}


# --------------------------------------------------------------- Adzuna adapter

def _adzuna_fixture(description: str = "Great <b>role</b> &amp; team.") -> dict:
    return {
        "results": [{
            "id": 123456,
            "title": "Senior Backend Engineer",
            "company": {"display_name": "Acme Corp"},
            "location": {"display_name": "Austin, TX, United States"},
            "redirect_url": "https://adzuna.com/job/123456",
            "description": description,
            "created": "2026-06-30T12:34:56Z",
            "salary_min": 120000,
            "salary_max": 160000,
        }],
        "count": 1,
    }


@responses.activate
def test_adzuna_normalizes_to_jobspy_shape(monkeypatch):
    monkeypatch.setattr(config, "ADZUNA_APP_ID", "test-id")
    monkeypatch.setattr(config, "ADZUNA_APP_KEY", "test-key")
    responses.add(responses.GET, adzuna_source.ADZUNA_SEARCH_URL,
                  json=_adzuna_fixture(), status=200)

    jobs = adzuna_source.scrape_uncached("backend engineer", {
        "search_term": "backend engineer", "location": "Austin, TX",
        "is_remote": False, "hours_old": 72, "results_wanted": 20,
    })

    assert len(jobs) == 1
    job = jobs[0]
    assert set(job.keys()) == POSTING_KEYS
    assert job["id"] == "adzuna:123456"
    assert job["site"] == "adzuna"
    assert job["title"] == "Senior Backend Engineer"
    assert job["company"] == "Acme Corp"
    assert job["location"] == "Austin, TX, United States"
    assert job["url"] == "https://adzuna.com/job/123456"
    assert job["date_posted"] == "2026-06-30"
    assert job["salary_text"] == "USD 120,000–160,000 yearly"
    # HTML entities unescaped, tags stripped
    assert job["description"] == "Great role & team."


@responses.activate
def test_adzuna_caps_description_at_12000_chars(monkeypatch):
    monkeypatch.setattr(config, "ADZUNA_APP_ID", "test-id")
    monkeypatch.setattr(config, "ADZUNA_APP_KEY", "test-key")
    responses.add(responses.GET, adzuna_source.ADZUNA_SEARCH_URL,
                  json=_adzuna_fixture(description="x" * 13000), status=200)

    jobs = adzuna_source.scrape_uncached("backend engineer", {
        "search_term": "backend engineer", "results_wanted": 20,
    })

    assert len(jobs[0]["description"]) == 12000


@responses.activate
def test_adzuna_maps_hours_old_to_days_and_folds_remote_into_query(monkeypatch):
    monkeypatch.setattr(config, "ADZUNA_APP_ID", "test-id")
    monkeypatch.setattr(config, "ADZUNA_APP_KEY", "test-key")
    responses.add(responses.GET, adzuna_source.ADZUNA_SEARCH_URL,
                  json={"results": [], "count": 0}, status=200)

    adzuna_source.scrape_uncached("backend engineer", {
        "search_term": "backend engineer", "location": "Remote",
        "is_remote": True, "hours_old": 25, "results_wanted": 20,
    })

    req = responses.calls[0].request
    assert "what=backend+engineer+remote" in req.url
    assert "max_days_old=2" in req.url  # ceil(25/24) == 2


def test_adzuna_returns_empty_without_keys_configured(monkeypatch):
    monkeypatch.setattr(config, "ADZUNA_APP_ID", "")
    monkeypatch.setattr(config, "ADZUNA_APP_KEY", "")
    # No responses.activate / responses.add — a real HTTP call here would
    # error out, proving scrape_uncached returns before ever making one.
    assert adzuna_source.scrape_uncached(
        "x", {"search_term": "x", "results_wanted": 5}) == []


@responses.activate
def test_adzuna_swallows_errors_and_returns_empty_list(monkeypatch):
    monkeypatch.setattr(config, "ADZUNA_APP_ID", "test-id")
    monkeypatch.setattr(config, "ADZUNA_APP_KEY", "test-key")
    responses.add(responses.GET, adzuna_source.ADZUNA_SEARCH_URL, status=500)

    jobs = adzuna_source.scrape_uncached(
        "x", {"search_term": "x", "results_wanted": 5})
    assert jobs == []


# ------------------------------------------------------------ search_runner

class RaisingSource:
    name = "bad"

    def __init__(self):
        self.calls = 0

    def search_uncached(self, profile_name, search):
        self.calls += 1
        raise RuntimeError("boom")


class ListSource:
    def __init__(self, name, jobs):
        self.name = name
        self._jobs = jobs
        self.calls = 0

    def search_uncached(self, profile_name, search):
        self.calls += 1
        return list(self._jobs)


class FlakySource:
    name = "flaky"

    def __init__(self, fail_times):
        self.calls = 0
        self.fail_times = fail_times

    def search_uncached(self, profile_name, search):
        self.calls += 1
        if self.calls <= self.fail_times:
            raise RuntimeError("boom")
        return [dict(JOB_A)]


def test_runner_merges_sources_one_raising_does_not_block_other(fresh_db):
    jobs_repo = SqliteJobRepo()
    bad = RaisingSource()
    good = ListSource("good", [dict(JOB_A)])
    runner = JobBoardSearchRunner(jobs_repo, [("bad", bad), ("good", good)])

    result = runner.run_search("profile", {"search_term": "x", "results_wanted": 5}, "user-1")

    assert bad.calls == 1
    assert good.calls == 1
    assert len(result) == 1
    assert result[0]["id"] == JOB_A["id"]


class PagingSource:
    """A source that returns `page_size` distinct postings per call, keyed by
    the offset search_runner passes — models a real board paginating with
    offset so the backfill loop can be exercised."""

    def __init__(self, name="paging"):
        self.name = name
        self.calls = 0
        self.offsets = []

    def search_uncached(self, profile_name, search):
        self.calls += 1
        offset = int(search.get("offset", 0))
        n = int(search.get("results_wanted", 20))
        self.offsets.append(offset)
        return [{**JOB_A, "id": f"test:job-{offset + i}"} for i in range(n)]


def _seed_seen(jobs_repo, ids):
    for jid in ids:
        jobs_repo.insert_job("user-1", {**JOB_A, "id": jid})


def test_backfill_pages_until_wanted_new_jobs(fresh_db):
    """First page is mostly already-seen — the runner pages via offset until
    it has collected results_wanted NEW jobs."""
    jobs_repo = SqliteJobRepo()
    # ids 0,1,2 already seen; page 0 (offset 0) yields ids 0-4 -> only 3,4 new
    _seed_seen(jobs_repo, ["test:job-0", "test:job-1", "test:job-2"])
    src = PagingSource()
    runner = JobBoardSearchRunner(jobs_repo, [("paging", src)])

    result = runner.run_search(
        "profile", {"search_term": "x", "results_wanted": 5}, "user-1")

    assert len(result) == 5           # 3,4 from page 0 + 5,6,7 from page 1
    assert src.calls == 2             # needed a second page
    assert src.offsets == [0, 5]
    assert {r["id"] for r in result} == {f"test:job-{i}" for i in (3, 4, 5, 6, 7)}


def test_backfill_stops_when_a_page_has_nothing_new(fresh_db):
    """A source that keeps returning a full page of already-seen jobs (e.g. a
    single-page API ignoring offset) is scraped once, not SCRAPE_MAX_PAGES
    times."""
    jobs_repo = SqliteJobRepo()
    _seed_seen(jobs_repo, [f"test:job-{i}" for i in range(5)])

    class AllSeenSource:
        name = "allseen"

        def __init__(self):
            self.calls = 0

        def search_uncached(self, profile_name, search):
            self.calls += 1
            n = int(search.get("results_wanted", 20))
            return [{**JOB_A, "id": f"test:job-{i}"} for i in range(n)]

    src = AllSeenSource()
    runner = JobBoardSearchRunner(jobs_repo, [("allseen", src)])
    result = runner.run_search(
        "profile", {"search_term": "x", "results_wanted": 5}, "user-1")

    assert result == []
    assert src.calls == 1             # zero-new page stops the backfill


def test_backfill_respects_max_pages(fresh_db, monkeypatch):
    """Never page past SCRAPE_MAX_PAGES even if still short of results_wanted."""
    monkeypatch.setattr(config, "SCRAPE_MAX_PAGES", 2)
    jobs_repo = SqliteJobRepo()
    src = PagingSource()
    runner = JobBoardSearchRunner(jobs_repo, [("paging", src)])

    # want 100 but each page only supplies 100 distinct; page 0 alone would
    # fill it — so force short pages by asking a page_size that under-delivers
    # relative to want via a source that returns fewer than results_wanted.
    class OneNewPerPage:
        name = "one"

        def __init__(self):
            self.calls = 0

        def search_uncached(self, profile_name, search):
            self.calls += 1
            offset = int(search.get("offset", 0))
            n = int(search.get("results_wanted", 20))
            # full page, but only one id is new each page (rest are a shared
            # already-appended id, deduped by seen_ids after page 0)
            out = [{**JOB_A, "id": f"test:job-new-{offset}"}]
            out += [{**JOB_A, "id": "test:job-shared"} for _ in range(n - 1)]
            return out

    src = OneNewPerPage()
    runner = JobBoardSearchRunner(jobs_repo, [("one", src)])
    result = runner.run_search(
        "profile", {"search_term": "x", "results_wanted": 5}, "user-1")

    assert src.calls == 2             # capped at SCRAPE_MAX_PAGES=2
    # page 0: job-new-0 + job-shared (2 new); page 1: job-new-<n> only (shared
    # already seen) -> 3 total, still under the wanted 5
    assert len(result) == 3


def test_runner_official_source_first_fills_budget_before_supplement(fresh_db):
    """When the first-listed source alone already satisfies results_wanted,
    the second (supplement) source is never even called."""
    jobs_repo = SqliteJobRepo()
    official = ListSource("official", [dict(JOB_A)])
    supplement = ListSource("supplement", [{**JOB_A, "id": "test:job-b"}])
    runner = JobBoardSearchRunner(jobs_repo, [("official", official), ("supplement", supplement)])

    result = runner.run_search("profile", {"search_term": "x", "results_wanted": 1}, "user-1")

    assert len(result) == 1
    assert official.calls == 1
    assert supplement.calls == 0


def test_breaker_opens_after_threshold_and_skips_until_cooldown(fresh_db, monkeypatch):
    monkeypatch.setattr(config, "SCRAPE_BREAKER_THRESHOLD", 3)
    jobs_repo = SqliteJobRepo()
    bad = RaisingSource()
    runner = JobBoardSearchRunner(jobs_repo, [("bad", bad)])
    search = {"search_term": "x", "results_wanted": 5}

    for _ in range(3):
        assert runner.run_search("profile", search, "user-1") == []
    assert bad.calls == 3

    state = poll_state_kv.get_kv("breaker:bad")
    assert state["fails"] == 3
    assert state["open_until"] is not None and state["open_until"] > time.time()

    # breaker open: source is skipped entirely, call count does not move
    assert runner.run_search("profile", search, "user-1") == []
    assert bad.calls == 3


def test_breaker_cooldown_expiry_retries_and_success_resets(fresh_db, monkeypatch):
    monkeypatch.setattr(config, "SCRAPE_BREAKER_THRESHOLD", 3)
    jobs_repo = SqliteJobRepo()
    flaky = FlakySource(fail_times=3)
    runner = JobBoardSearchRunner(jobs_repo, [("flaky", flaky)])
    search = {"search_term": "x", "results_wanted": 5}

    for _ in range(3):
        runner.run_search("profile", search, "user-1")
    assert flaky.calls == 3
    state = poll_state_kv.get_kv("breaker:flaky")
    assert state["open_until"] is not None

    # still within cooldown: skipped
    runner.run_search("profile", search, "user-1")
    assert flaky.calls == 3

    # manually expire the cooldown (equivalent to waiting it out)
    poll_state_kv.set_kv("breaker:flaky", {**state, "open_until": time.time() - 1})

    result = runner.run_search("profile", search, "user-2")
    assert flaky.calls == 4  # retried once cooldown passed
    assert len(result) == 1  # this call succeeds (fail_times exhausted)

    assert poll_state_kv.get_kv("breaker:flaky") == {"fails": 0, "open_until": None}


# ------------------------------------------------------------ config default

def test_default_job_sources_without_adzuna_keys_is_jobspy_only():
    assert config._default_job_sources("", "") == "jobspy"


def test_default_job_sources_with_adzuna_keys_puts_adzuna_first():
    assert config._default_job_sources("id", "key") == "adzuna,jobspy"


def test_wiring_source_registry_is_jobspy_only_without_adzuna_keys():
    """End-to-end proof, not just the pure default-string helper above: the
    real composition root, under the test environment's actual env (no
    ADZUNA_APP_ID/KEY set — see tests/conftest.py), wires exactly today's
    JobSpy-only behavior."""
    from jobwatch.container import wiring
    assert [n for n, _ in wiring._search_runner._sources] == ["jobspy"]


# ------------------------------------------------------------- fingerprint

def test_fingerprint_normalizes_case_whitespace_and_location_suffix():
    a = fingerprint_helper.compute(" Acme Corp ", "Backend Engineer", "Austin, TX")
    b = fingerprint_helper.compute("acme corp", "backend engineer",
                                   "austin, TX, United States")
    assert a == b


def test_fingerprint_differs_for_different_postings():
    a = fingerprint_helper.compute("Acme", "Backend Engineer", "Austin, TX")
    b = fingerprint_helper.compute("Acme", "Frontend Engineer", "Austin, TX")
    assert a != b


# --------------------------------------------------------- dedupe (repo level)

def test_has_recent_fingerprint_true_within_window_same_user(fresh_db):
    jobs_repo = SqliteJobRepo()
    fp = fingerprint_helper.compute("Acme", "Backend Engineer", "Austin, TX")
    jobs_repo.insert_job("user-1", {**JOB_A, "fingerprint": fp})

    assert jobs_repo.has_recent_fingerprint("user-1", fp, days=14) is True


def test_has_recent_fingerprint_false_for_different_user(fresh_db):
    jobs_repo = SqliteJobRepo()
    fp = fingerprint_helper.compute("Acme", "Backend Engineer", "Austin, TX")
    jobs_repo.insert_job("user-1", {**JOB_A, "fingerprint": fp})

    assert jobs_repo.has_recent_fingerprint("user-2", fp, days=14) is False


def test_has_recent_fingerprint_false_outside_window(fresh_db):
    jobs_repo = SqliteJobRepo()
    fp = fingerprint_helper.compute("Acme", "Backend Engineer", "Austin, TX")
    jobs_repo.insert_job("user-1", {**JOB_A, "fingerprint": fp})
    with conn() as c:
        c.execute("UPDATE jobs SET first_seen = datetime('now', '-15 days') "
                  "WHERE user_id=? AND id=?", ("user-1", JOB_A["id"]))

    assert jobs_repo.has_recent_fingerprint("user-1", fp, days=14) is False


def test_has_recent_fingerprint_false_when_no_fingerprint_stored(fresh_db):
    """Direct insert_job callers that don't pass a fingerprint (e.g. tests
    predating this feature) must not accidentally match every other
    fingerprint-less row via a NULL=NULL comparison."""
    jobs_repo = SqliteJobRepo()
    jobs_repo.insert_job("user-1", dict(JOB_A))
    fp = fingerprint_helper.compute("Acme", "Backend Engineer", "Austin, TX")

    assert jobs_repo.has_recent_fingerprint("user-1", fp, days=14) is False


# ---------------------------------------------------- dedupe (poll_user level)

class DupeStubSearchRunner:
    """Returns two postings that fingerprint-match (same company/title/city)
    under different ids/sites, simulating the same real posting arriving
    from two configured sources in one run_search call — search_runner
    itself already merges sources in config.JOB_SOURCES order, so the
    "official" entry listed first here stands in for that ordering."""

    def __init__(self, jobs):
        self._jobs = jobs
        self.calls = 0

    def run_search(self, profile_name, search, user_id):
        self.calls += 1
        return list(self._jobs) if self.calls == 1 else []


class FixedScoringLLM:
    def score_job(self, criteria, effort_prompt, job, resume_md="", user_id=""):
        return Score(fit_pct=50, rationale="ok", effort="")


class NoopNotifier:
    def send_job_alert(self, *a, **kw):
        return True

    def send_simple(self, *a, **kw):
        raise AssertionError("not expected")


def test_poll_user_skips_cross_source_duplicate_within_window(auth_client):
    client, user, _password = auth_client
    user_id = user["id"]

    resp = client.put("/api/profile", json={
        "notify_threshold": 70,
        "criteria": "backend engineer",
        "effort_prompt": "",
        "tailor_resume": False,
        "cover_letter": False,
        "score_with_resume": False,
        "active": True,
        "searches": [{
            "search_term": "backend engineer", "location": "Austin, TX",
            "is_remote": False, "results_wanted": 20, "hours_old": 72,
        }],
    })
    assert resp.status_code == 200, resp.text

    official = {
        "id": "adzuna:1", "site": "adzuna", "title": "Backend Engineer",
        "company": "Acme", "location": "Austin, TX", "remote": 0,
        "url": "https://example.com/1", "salary_text": None,
        "description": "Official listing.", "date_posted": "2026-07-01",
    }
    scraped_dupe = {
        "id": "linkedin:2", "site": "linkedin", "title": "Backend Engineer",
        "company": "Acme", "location": "Austin, TX, United States", "remote": 0,
        "url": "https://example.com/2", "salary_text": None,
        "description": "Same job, different source.", "date_posted": "2026-07-01",
    }

    profiles = SqliteProfileRepo()
    jobs = SqliteJobRepo()
    usage = SqliteUsageRepo()
    poll_state = SqlitePollStateRepo()
    search_runner = DupeStubSearchRunner([official, scraped_dupe])

    poll_user = PollUser(profiles, jobs, usage, poll_state, NoopNotifier(),
                        FixedScoringLLM(), search_runner, StubEntitlement(),
                        jobs_per_poll_cap=250, scrape_sleep=0, score_sleep=0)
    prof = profiles.get_profile(user_id)
    poll_user.execute(prof)

    all_jobs = jobs.list_all_for_user(user_id)
    assert len(all_jobs) == 1
    assert all_jobs[0].id == "adzuna:1"  # listed first, so it wins


@pytest.mark.parametrize("days_ago,expect_inserted", [(20, True), (1, False)])
def test_poll_user_reinserts_duplicate_once_outside_window(
        auth_client, days_ago, expect_inserted):
    """Complement of the within-window test: an existing fingerprint older
    than the dedupe window must NOT block a new source's copy of the same
    posting from being inserted."""
    client, user, _password = auth_client
    user_id = user["id"]

    resp = client.put("/api/profile", json={
        "notify_threshold": 70,
        "criteria": "backend engineer",
        "effort_prompt": "",
        "tailor_resume": False,
        "cover_letter": False,
        "score_with_resume": False,
        "active": True,
        "searches": [{
            "search_term": "backend engineer", "location": "Austin, TX",
            "is_remote": False, "results_wanted": 20, "hours_old": 72,
        }],
    })
    assert resp.status_code == 200, resp.text

    jobs = SqliteJobRepo()
    fp = fingerprint_helper.compute("Acme", "Backend Engineer", "Austin, TX")
    jobs.insert_job(user_id, {
        "id": "adzuna:old", "site": "adzuna", "title": "Backend Engineer",
        "company": "Acme", "location": "Austin, TX", "remote": 0,
        "url": "https://example.com/old", "salary_text": None,
        "description": "Old listing.", "date_posted": "2026-06-01",
        "fingerprint": fp,
    })
    with conn() as c:
        c.execute("UPDATE jobs SET first_seen = datetime('now', ?) "
                  "WHERE user_id=? AND id=?",
                  (f"-{days_ago} days", user_id, "adzuna:old"))

    new_copy = {
        "id": "linkedin:new", "site": "linkedin", "title": "Backend Engineer",
        "company": "Acme", "location": "Austin, TX, United States", "remote": 0,
        "url": "https://example.com/new", "salary_text": None,
        "description": "New copy, same posting.", "date_posted": "2026-07-01",
    }

    profiles = SqliteProfileRepo()
    usage = SqliteUsageRepo()
    poll_state = SqlitePollStateRepo()
    search_runner = DupeStubSearchRunner([new_copy])

    poll_user = PollUser(profiles, jobs, usage, poll_state, NoopNotifier(),
                        FixedScoringLLM(), search_runner, StubEntitlement(),
                        jobs_per_poll_cap=250, scrape_sleep=0, score_sleep=0)
    prof = profiles.get_profile(user_id)
    poll_user.execute(prof)

    got_new_copy = jobs.get_job(user_id, "linkedin:new") is not None
    assert got_new_copy is expect_inserted
