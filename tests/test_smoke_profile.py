"""Smoke tests for the profile + resume APIs (PUT /api/profile, PUT
/api/resume) — behavior-level via HTTP, persistence verified by re-reading
through jobwatch.infrastructure.sqlite.profiles."""
from jobwatch.infrastructure.sqlite import profiles as profiles_repo


def test_put_profile_persists(auth_client):
    client, user, _password = auth_client
    payload = {
        "notify_threshold": 65,
        "criteria": "Senior backend engineer, remote only, Python.",
        "effort_prompt": "Estimate on-call burden.",
        "tailor_resume": True,
        "cover_letter": False,
        "score_with_resume": True,
        "max_resume_pages": 2,
        "active": True,
        "searches": [
            {
                "search_term": "backend engineer",
                "location": "Remote",
                "is_remote": True,
                "results_wanted": 20,
                "hours_old": 48,
            }
        ],
    }
    resp = client.put("/api/profile", json=payload)
    assert resp.status_code == 200
    assert resp.text == "saved"

    prof = profiles_repo.get_profile(user["id"])
    assert prof["notify_threshold"] == 65
    assert prof["criteria"] == payload["criteria"]
    assert prof["effort_prompt"] == payload["effort_prompt"]
    assert bool(prof["tailor_resume"]) is True
    assert bool(prof["cover_letter"]) is False
    assert bool(prof["score_with_resume"]) is True
    assert prof["max_resume_pages"] == 2
    assert bool(prof["active"]) is True
    assert len(prof["searches"]) == 1
    assert prof["searches"][0]["search_term"] == "backend engineer"
    assert prof["searches"][0]["is_remote"] is True
    assert prof["searches"][0]["hours_old"] == 48


def test_put_profile_requires_auth(client):
    resp = client.put("/api/profile", json={
        "notify_threshold": 50,
        "criteria": "x",
        "effort_prompt": "",
        "tailor_resume": False,
        "active": True,
        "searches": [],
    })
    assert resp.status_code == 401


def test_put_resume_persists(auth_client):
    client, user, _password = auth_client
    resume_md = "# Jane Doe\n\n## Experience\n- Built things.\n"
    resp = client.put("/api/resume", content=resume_md)
    assert resp.status_code == 200
    assert resp.text == "saved"
    assert profiles_repo.get_resume_md(user["id"]) == resume_md


def test_put_resume_too_large_is_rejected(auth_client):
    client, user, _password = auth_client
    too_big = "x" * 60_001
    resp = client.put("/api/resume", content=too_big)
    assert resp.status_code == 413
    assert profiles_repo.get_resume_md(user["id"]) == ""


def test_locations_short_query_returns_empty(auth_client):
    # under the 2-char minimum: answered locally, no geocoder call
    client, _user, _password = auth_client
    resp = client.get("/api/locations", params={"q": "a"})
    assert resp.status_code == 200
    assert resp.json() == {"locations": []}


def test_locations_proxies_geocoder(auth_client):
    import responses
    from jobwatch.container import config
    from jobwatch.infrastructure import photon_location as pl
    pl._lookup.cache_clear()
    client, _user, _password = auth_client
    with responses.RequestsMock() as rsps:
        rsps.add(responses.GET, config.PHOTON_URL, status=200, json={"features": [
            {"properties": {"name": "Denver", "state": "Colorado",
                            "country": "United States", "countrycode": "US"}},
        ]})
        resp = client.get("/api/locations", params={"q": "denver"})
    assert resp.status_code == 200
    assert resp.json() == {"locations": ["Denver, CO"]}
    pl._lookup.cache_clear()
