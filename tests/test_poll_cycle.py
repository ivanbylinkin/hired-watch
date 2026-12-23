"""Integration test for the poll-cycle use cases (jobwatch/application/
run_poll_cycle.py + poll_user.py), wired against real sqlite repos but with
the search/scoring/notify gateways stubbed — proving RunPollCycle.execute()
actually drives PollUser end to end: scrape -> insert -> score -> notify
above threshold, with real usage/job/poll-state persistence.

Deps are constructed directly (not read off container.wiring) with stubs
substituted for SearchRunner/ScoringLLM/Notifier — that's the point of the
application layer depending on Protocols via constructor injection.
"""
from jobwatch.application.poll_user import PollUser
from jobwatch.application.run_poll_cycle import RunPollCycle
from jobwatch.domain.entitlements import Entitlement, TIER_PREMIUM
from jobwatch.domain.errors import CreditExhausted


class StubEntitlement:
    """PollUser reads limits["score_month"] (monthly eval cap) and
    limits["score"] (daily safety) from the entitlement — high defaults here
    so scoring isn't throttled in these end-to-end tests."""

    def __init__(self, score_month=100_000, score=3000):
        self._limits = {"score_month": score_month, "score": score}

    def execute(self, user_id):
        return Entitlement(active=True, plan="active", tier=TIER_PREMIUM,
                           limits=self._limits)
from jobwatch.domain.values import Score
from jobwatch.infrastructure.sqlite.connection import conn
from jobwatch.infrastructure.sqlite.jobs import SqliteJobRepo
from jobwatch.infrastructure.sqlite.poll_state import SqlitePollStateRepo
from jobwatch.infrastructure.sqlite.profiles import SqliteProfileRepo
from jobwatch.infrastructure.sqlite.usage import SqliteUsageRepo

JOB_GOOD = {
    "id": "test:job-good", "site": "indeed", "title": "Senior Backend Engineer",
    "company": "Acme", "location": "Remote", "remote": 1,
    "url": "https://example.com/good", "salary_text": "$180k",
    "description": "Great backend role in Python, fully remote.",
    "date_posted": "2026-07-01",
}
JOB_BAD = {
    "id": "test:job-bad", "site": "indeed", "title": "Retail Cashier",
    "company": "Mart Co", "location": "Onsite", "remote": 0,
    "url": "https://example.com/bad", "salary_text": None,
    "description": "In-person retail position.",
    "date_posted": "2026-07-01",
}


class StubSearchRunner:
    """Returns the two fixture postings on the user's one configured search,
    nothing on any subsequent call (mirrors a real run: postings are only
    "new" once)."""

    def __init__(self):
        self.calls = []

    def run_search(self, profile_name, search, user_id):
        self.calls.append((profile_name, search, user_id))
        if len(self.calls) == 1:
            return [dict(JOB_GOOD), dict(JOB_BAD)]
        return []


class StubScoringLLM:
    """(85, "good fit", "chill") for the good posting, (30, "bad", "") for
    the other — matches the task spec's two fixed scores."""

    def score_job(self, criteria, effort_prompt, job, resume_md="", user_id=""):
        if job["id"] == JOB_GOOD["id"]:
            return Score(fit_pct=85, rationale="good fit", effort="chill")
        return Score(fit_pct=30, rationale="bad", effort="")


class StubNotifier:
    def __init__(self):
        self.alerts = []

    def send_job_alert(self, topic, job, fit, rationale, effort, tailorable,
                       action_token="", coverable=False):
        self.alerts.append({"topic": topic, "job_id": job["id"], "fit": fit})
        return True

    def send_simple(self, *a, **kw):
        raise AssertionError("send_simple should not be called by this test")


class CreditExhaustedScoringLLM:
    """Every call raises CreditExhausted, simulating a user whose per-user
    OpenRouter credit cap 402'd — scoring has no fallback for this (see
    scoring_llm.py), so the poller should leave jobs unscored, set a clear
    per-user status message, and otherwise finish the cycle cleanly."""

    def score_job(self, criteria, effort_prompt, job, resume_md="", user_id=""):
        raise CreditExhausted(f"user {user_id} exhausted their monthly cap")


def _usage_score_count(user_id: str) -> int:
    with conn() as c:
        row = c.execute(
            "SELECT count FROM usage WHERE user_id=? AND kind='score'",
            (user_id,)).fetchone()
        return row["count"] if row else 0


def test_run_poll_cycle_scrapes_scores_and_notifies(auth_client):
    client, user, _password = auth_client
    user_id = user["id"]

    resp = client.put("/api/profile", json={
        "notify_threshold": 70,
        "criteria": "Senior backend engineer, remote only, Python.",
        "effort_prompt": "Estimate on-call burden.",
        "tailor_resume": False,
        "cover_letter": False,
        "score_with_resume": False,
        "active": True,
        "searches": [{
            "search_term": "backend engineer",
            "location": "Remote",
            "is_remote": True,
            "results_wanted": 20,
            "hours_old": 72,
        }],
    })
    assert resp.status_code == 200, resp.text

    profiles = SqliteProfileRepo()
    jobs = SqliteJobRepo()
    usage = SqliteUsageRepo()
    poll_state = SqlitePollStateRepo()
    search_runner = StubSearchRunner()
    scoring = StubScoringLLM()
    notifier = StubNotifier()

    poll_user = PollUser(profiles, jobs, usage, poll_state, notifier, scoring,
                        search_runner, StubEntitlement(),
                        jobs_per_poll_cap=250, scrape_sleep=0, score_sleep=0)
    cycle = RunPollCycle(profiles, poll_state, poll_user, poll_concurrency=2)

    cycle.execute()

    # scraped + inserted both postings
    all_jobs = jobs.list_jobs(user_id)
    assert len(all_jobs) == 2
    by_id = {j.id: j for j in all_jobs}
    assert by_id[JOB_GOOD["id"]].score == 85
    assert by_id[JOB_BAD["id"]].score == 30

    # only the >=70 posting got notified
    assert by_id[JOB_GOOD["id"]].notified == 1
    assert by_id[JOB_BAD["id"]].notified == 0
    assert len(notifier.alerts) == 1
    assert notifier.alerts[0]["job_id"] == JOB_GOOD["id"]

    # usage ledger counted both scoring calls
    assert _usage_score_count(user_id) == 2

    # per-user status settled back to idle, no error, both jobs accounted for
    st = poll_state.load_all_user_status()[user_id]
    assert st["running"] is False
    assert st["error"] is None
    assert st["new_jobs"] == 2
    assert st["scored"] == 2
    assert st["notified"] == 1

    # cycle itself finished cleanly
    cycle_state = poll_state.get_cycle_state()
    assert cycle_state["state"] == "idle"
    assert cycle_state["error"] is None

    # exactly one scrape call (the single configured search) — no reruns
    assert len(search_runner.calls) == 1


def test_run_poll_cycle_credit_exhausted_leaves_jobs_unscored(auth_client):
    """CreditExhausted must be handled like RateLimited (jobs deferred, no
    crash) but with its own distinct, user-facing status message — and the
    cycle overall must still finish cleanly (one user's exhausted cap must
    not blow up the whole poll cycle)."""
    client, user, _password = auth_client
    user_id = user["id"]

    resp = client.put("/api/profile", json={
        "notify_threshold": 70,
        "criteria": "Senior backend engineer, remote only, Python.",
        "effort_prompt": "Estimate on-call burden.",
        "tailor_resume": False,
        "cover_letter": False,
        "score_with_resume": False,
        "active": True,
        "searches": [{
            "search_term": "backend engineer",
            "location": "Remote",
            "is_remote": True,
            "results_wanted": 20,
            "hours_old": 72,
        }],
    })
    assert resp.status_code == 200, resp.text

    profiles = SqliteProfileRepo()
    jobs = SqliteJobRepo()
    usage = SqliteUsageRepo()
    poll_state = SqlitePollStateRepo()
    search_runner = StubSearchRunner()
    scoring = CreditExhaustedScoringLLM()
    notifier = StubNotifier()

    poll_user = PollUser(profiles, jobs, usage, poll_state, notifier, scoring,
                        search_runner, StubEntitlement(),
                        jobs_per_poll_cap=250, scrape_sleep=0, score_sleep=0)
    cycle = RunPollCycle(profiles, poll_state, poll_user, poll_concurrency=2)

    cycle.execute()

    # both scraped jobs stay unscored (score NULL) — no fallback attempt.
    # list_jobs defaults to WHERE score >= 0, which SQL-excludes NULL scores,
    # so list_unscored (score IS NULL OR < 0) is the one that actually shows
    # them.
    unscored = jobs.list_unscored(user_id)
    assert len(unscored) == 2
    assert len(notifier.alerts) == 0

    # distinct, clear status message — not a generic exception string
    st = poll_state.load_all_user_status()[user_id]
    assert st["running"] is False
    assert st["error"] == "monthly LLM budget reached — scoring resumes on the 1st"
    assert st["deferred"] == 2

    # the cycle itself still finished cleanly — one user's exhausted cap
    # must not be mistaken for a cycle-level failure
    cycle_state = poll_state.get_cycle_state()
    assert cycle_state["state"] == "idle"
    assert cycle_state["error"] is None


def test_run_poll_cycle_stops_at_monthly_evaluation_cap(auth_client):
    """The per-tier MONTHLY evaluation cap (StubEntitlement(score_month=1))
    stops scoring after the cap is spent — the rest are deferred with the
    monthly-cap message, not scored."""
    client, user, _password = auth_client
    user_id = user["id"]

    resp = client.put("/api/profile", json={
        "notify_threshold": 70,
        "criteria": "Senior backend engineer, remote only, Python.",
        "effort_prompt": "Estimate on-call burden.",
        "tailor_resume": False, "cover_letter": False,
        "score_with_resume": False, "active": True,
        "searches": [{
            "search_term": "backend engineer", "location": "Remote",
            "is_remote": True, "results_wanted": 20, "hours_old": 72,
        }],
    })
    assert resp.status_code == 200, resp.text

    profiles = SqliteProfileRepo()
    jobs = SqliteJobRepo()
    usage = SqliteUsageRepo()
    poll_state = SqlitePollStateRepo()
    search_runner = StubSearchRunner()   # yields 2 jobs
    scoring = StubScoringLLM()
    notifier = StubNotifier()

    poll_user = PollUser(profiles, jobs, usage, poll_state, notifier, scoring,
                        search_runner, StubEntitlement(score_month=1),
                        jobs_per_poll_cap=250, scrape_sleep=0, score_sleep=0)
    RunPollCycle(profiles, poll_state, poll_user, poll_concurrency=2).execute()

    # exactly one job scored (the monthly cap), one deferred
    assert len(jobs.list_unscored(user_id)) == 1
    st = poll_state.load_all_user_status()[user_id]
    assert st["scored"] == 1
    assert st["deferred"] == 1
    assert st["error"] == "monthly evaluation limit reached — resets on the 1st"
    # the monthly counter row recorded the one scored job
    assert _usage_score_count(user_id) == 1
