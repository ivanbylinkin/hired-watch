"""Tests for the 'evaluate a job you found' feature: URL parsing, and the
/found route end to end (pasted-description path, with scoring stubbed).
"""
import pytest

from jobwatch.container import wiring
from jobwatch.domain.errors import CreditExhausted, RateLimited
from jobwatch.infrastructure import scoring_llm
from jobwatch.infrastructure.job_url_fetch import job_from_pasted, parse_job_url
from jobwatch.infrastructure.sqlite import jobs as jobs_repo

# ------------------------------------------------------------------ URL parse

def test_parse_linkedin_view_url():
    site, jid = parse_job_url(
        "https://www.linkedin.com/jobs/view/3901234567/?trk=foo")
    assert (site, jid) == ("linkedin", "3901234567")


def test_parse_linkedin_current_job_id():
    site, jid = parse_job_url(
        "https://www.linkedin.com/jobs/search/?currentJobId=4009876543")
    assert (site, jid) == ("linkedin", "4009876543")


def test_parse_indeed_jk():
    site, jid = parse_job_url("https://www.indeed.com/viewjob?jk=abc123def456")
    assert (site, jid) == ("indeed", "abc123def456")


def test_parse_unrecognized_returns_none():
    assert parse_job_url("https://example.com/careers/123") is None
    assert parse_job_url("") is None


def test_job_from_pasted_shapes_a_posting():
    job = job_from_pasted("Great Python role, fully remote.",
                          url="https://www.indeed.com/viewjob?jk=deadbeef",
                          title="Backend Eng", company="Acme")
    assert job["site"] == "indeed"
    assert job["title"] == "Backend Eng"
    assert job["company"] == "Acme"
    assert job["description"].startswith("Great Python")
    assert job["id"].startswith("indeed:")


# ------------------------------------------------------------------ /found route

_PROFILE = {
    "notify_threshold": 65,
    "criteria": "Senior backend engineer, remote only, Python.",
    "effort_prompt": "Estimate on-call burden.",
    "tailor_resume": False,
    "cover_letter": False,
    "score_with_resume": False,
    "max_resume_pages": 1,
    "active": True,
    "searches": [{"search_term": "backend engineer", "location": "Remote",
                  "is_remote": True, "results_wanted": 20, "hours_old": 48}],
}


def _set_profile(client):
    resp = client.put("/api/profile", json=_PROFILE)
    assert resp.status_code == 200, resp.text


def test_found_paste_scores_and_persists(auth_client, monkeypatch):
    client, user, _ = auth_client
    _set_profile(client)
    monkeypatch.setattr(
        scoring_llm, "score_job",
        lambda *a, **k: (91, "Strong Python + remote match.", "low on-call"))

    resp = client.post("/found", data={
        "url": "https://www.indeed.com/viewjob?jk=abc123",
        "description": "Senior Python backend role, fully remote, no on-call.",
        "title": "Senior Backend Engineer", "company": "Acme",
    })
    assert resp.status_code == 200, resp.text
    assert "91" in resp.text
    assert "Strong Python" in resp.text

    # persisted so it shows on the normal dashboard
    rows = jobs_repo.list_all_for_user(user["id"])
    assert any(r["company"] == "Acme" and r["score"] == 91 for r in rows)


def test_found_unresolvable_url_asks_for_paste(auth_client, monkeypatch):
    client, _user, _ = auth_client
    _set_profile(client)
    # indeed URL, no pasted text -> fetch_by_url returns None -> needs paste
    resp = client.post("/found", data={
        "url": "https://www.indeed.com/viewjob?jk=xyz789", "description": "",
    })
    assert resp.status_code == 200
    assert "paste the job description" in resp.text.lower()


def test_found_credit_exhausted_shows_error_not_500(auth_client, monkeypatch):
    """evaluate_found_job runs scoring synchronously (unlike the poller), so
    domain.errors.CreditExhausted/RateLimited must be caught in the route or
    they 500 the request instead of leaving the job unscored (poll_user.py
    already handles both for the background poller)."""
    client, _user, _ = auth_client
    _set_profile(client)

    def boom(*a, **k):
        raise CreditExhausted("cap hit")
    monkeypatch.setattr(wiring.evaluate_found_job, "execute", boom)

    resp = client.post("/found", data={
        "url": "https://www.linkedin.com/jobs/view/4448562092/", "description": "",
    })
    assert resp.status_code == 200
    assert "budget" in resp.text.lower()


def test_found_rate_limited_shows_error_not_500(auth_client, monkeypatch):
    client, _user, _ = auth_client
    _set_profile(client)

    def boom(*a, **k):
        raise RateLimited("saturated")
    monkeypatch.setattr(wiring.evaluate_found_job, "execute", boom)

    resp = client.post("/found", data={
        "url": "https://www.linkedin.com/jobs/view/4448562092/", "description": "",
    })
    assert resp.status_code == 200
    assert "rate-limited" in resp.text.lower()


def test_found_form_renders_for_authed_user(auth_client):
    client, _user, _ = auth_client
    resp = client.get("/found")
    assert resp.status_code == 200
    assert "Evaluate a job you found" in resp.text
