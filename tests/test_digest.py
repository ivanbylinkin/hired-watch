"""Daily email digest (application/send_daily_digests.py) + the ntfy-test
verification stamp it keys off.

Policy matrix under test (see the use case docstring):
  auto (email_digest NULL) + ntfy never verified  -> send
  auto + ntfy verified                            -> skip
  on (1) + verified                               -> send
  off (0)                                         -> never
  Free plan (no entitlement gate — digest is a Free feature) -> send
plus window semantics (marker advance, old/below-threshold exclusion, row
cap), failure isolation, the /api/ntfy/test verification stamp, the
settings round-trip, and the rendered email content.
"""
from jobwatch.application.send_daily_digests import SendDailyDigests
from jobwatch.infrastructure import ntfy_notifier, resend_email
from jobwatch.infrastructure.sqlite import connection as db_connection
from jobwatch.infrastructure.sqlite.jobs import SqliteJobRepo
from jobwatch.infrastructure.sqlite.poll_state import SqlitePollStateRepo
from jobwatch.infrastructure.sqlite.profiles import SqliteProfileRepo
from jobwatch.infrastructure.sqlite.users import SqliteUserRepo

_users = SqliteUserRepo()
_profiles = SqliteProfileRepo()
_jobs = SqliteJobRepo()
_poll_state = SqlitePollStateRepo()


class StubEmailSender:
    """Captures send_digest calls; can be told to fail (return False) or
    blow up (raise) for specific addresses."""

    def __init__(self, ok: bool = True, raise_for: tuple = ()):
        self.sent = []
        self.ok = ok
        self.raise_for = set(raise_for)

    def send_digest(self, email, display_name, jobs, dashboard_url):
        if email in self.raise_for:
            raise RuntimeError("smtp exploded")
        self.sent.append({"email": email, "display_name": display_name,
                          "jobs": jobs, "dashboard_url": dashboard_url})
        return self.ok


def _make_digest(sender) -> SendDailyDigests:
    return SendDailyDigests(_users, _profiles, _jobs, _poll_state, sender,
                            "http://testserver")


def _mk_user(uid: str, *, verified: bool = False, digest=None,
             threshold: int = 70, confirmed: bool = True,
             profile_active: bool = True, plan: str | None = None) -> str:
    email = f"{uid}@example.com"
    _users.create_user(uid, email, "hash", uid.title(), f"jw-{uid}", f"{uid}.tok")
    if confirmed:
        _users.confirm_email(uid)
    if plan:
        _users.set_plan(uid, plan, None, None)
    with db_connection.conn() as c:
        c.execute(
            "UPDATE profiles SET email_digest=?, notify_threshold=?, active=?"
            + (", ntfy_verified_at=datetime('now')" if verified else "")
            + " WHERE user_id=?",
            (digest, threshold, int(profile_active), uid))
    return email


def _add_job(uid: str, job_id: str, score: int | None,
             first_seen: str | None = None):
    _jobs.insert_job(uid, {
        "id": job_id, "site": "test", "title": f"Title {job_id}",
        "company": "Acme", "location": "Remote", "remote": 1,
        "url": f"https://jobs.example/{job_id}", "salary_text": None,
        "description": "desc", "date_posted": None})
    if score is not None:
        _jobs.set_score(uid, job_id, score, "fits", "low")
    if first_seen:
        with db_connection.conn() as c:
            c.execute("UPDATE jobs SET first_seen=? WHERE user_id=? AND id=?",
                      (first_seen, uid, job_id))


def _marker(uid: str):
    return _poll_state.get_kv(f"digest_last:{uid}")


# ------------------------------------------------------------ policy matrix

def test_auto_unverified_sends(fresh_db):
    email = _mk_user("u1", verified=False, digest=None)
    _add_job("u1", "j1", 90)
    sender = StubEmailSender()
    result = _make_digest(sender).execute()
    assert result.sent == 1 and result.scanned == 1
    assert sender.sent[0]["email"] == email
    assert sender.sent[0]["jobs"][0]["title"] == "Title j1"


def test_auto_verified_skips(fresh_db):
    _mk_user("u1", verified=True, digest=None)
    _add_job("u1", "j1", 90)
    sender = StubEmailSender()
    result = _make_digest(sender).execute()
    assert result.sent == 0 and result.skipped == 1
    assert sender.sent == []


def test_on_verified_sends(fresh_db):
    _mk_user("u1", verified=True, digest=1)
    _add_job("u1", "j1", 90)
    sender = StubEmailSender()
    assert _make_digest(sender).execute().sent == 1


def test_off_never_sends(fresh_db):
    _mk_user("u1", verified=False, digest=0)
    _add_job("u1", "j1", 90)
    sender = StubEmailSender()
    assert _make_digest(sender).execute().sent == 0
    assert sender.sent == []


def test_free_plan_still_sends(fresh_db):
    # The daily digest is a Free-tier feature — a plan 'none' (Free) user with
    # the digest setting on still gets it; no entitlement gate anymore.
    _mk_user("u1", verified=False, digest=1)
    _add_job("u1", "j1", 90)
    sender = StubEmailSender()
    assert _make_digest(sender).execute().sent == 1


def test_active_plan_sends(fresh_db):
    _mk_user("u1", verified=False, digest=1, plan="active")
    _add_job("u1", "j1", 90)
    sender = StubEmailSender()
    assert _make_digest(sender).execute().sent == 1


def test_inactive_profile_skips(fresh_db):
    _mk_user("u1", digest=1, profile_active=False)
    _add_job("u1", "j1", 90)
    sender = StubEmailSender()
    assert _make_digest(sender).execute().sent == 0


# --------------------------------------------------------- window semantics

def test_below_threshold_excluded(fresh_db):
    _mk_user("u1", threshold=70)
    _add_job("u1", "hi", 85)
    _add_job("u1", "lo", 65)
    _add_job("u1", "unscored", None)
    sender = StubEmailSender()
    assert _make_digest(sender).execute().sent == 1
    ids = [j["title"] for j in sender.sent[0]["jobs"]]
    assert ids == ["Title hi"]


def test_job_older_than_window_excluded(fresh_db):
    # no marker yet -> default window is the last 24h; a week-old job is out
    _mk_user("u1")
    _add_job("u1", "old", 95, first_seen="2020-01-01 00:00:00")
    sender = StubEmailSender()
    result = _make_digest(sender).execute()
    assert result.sent == 0
    assert sender.sent == []
    # empty scan still advances the marker
    assert _marker("u1") is not None


def test_job_older_than_marker_excluded(fresh_db):
    _mk_user("u1")
    _add_job("u1", "j1", 95)  # first_seen = now
    _poll_state.set_kv("digest_last:u1", {"at": "2030-01-01 00:00:00"})
    sender = StubEmailSender()
    assert _make_digest(sender).execute().sent == 0
    assert sender.sent == []


def test_cap_20_rows_sorted_score_desc(fresh_db):
    _mk_user("u1", threshold=0)
    for i in range(25):
        _add_job("u1", f"j{i}", 70 + i)
    sender = StubEmailSender()
    assert _make_digest(sender).execute().sent == 1
    rows = sender.sent[0]["jobs"]
    assert len(rows) == 20
    scores = [r["score"] for r in rows]
    assert scores == sorted(scores, reverse=True)
    assert scores[0] == 94  # best first, worst 5 dropped by the cap


def test_marker_advances_on_send_and_second_run_is_empty(fresh_db):
    _mk_user("u1")
    _add_job("u1", "j1", 90)
    sender = StubEmailSender()
    digest = _make_digest(sender)
    assert digest.execute().sent == 1
    assert _marker("u1") is not None
    # same job is inside the already-digested window now -> nothing new
    assert digest.execute().sent == 0
    assert len(sender.sent) == 1


def test_empty_scan_no_email_marker_advanced(fresh_db):
    _mk_user("u1")
    sender = StubEmailSender()
    result = _make_digest(sender).execute()
    assert result.sent == 0 and result.skipped == 1
    assert sender.sent == []
    assert _marker("u1") is not None


def test_failed_send_does_not_advance_marker(fresh_db):
    _mk_user("u1")
    _add_job("u1", "j1", 90)
    sender = StubEmailSender(ok=False)
    result = _make_digest(sender).execute()
    assert result.sent == 0
    assert _marker("u1") is None  # window retried next run


def test_one_user_failure_does_not_stop_others(fresh_db):
    boom = _mk_user("u1")
    _mk_user("u2")
    _add_job("u1", "j1", 90)
    _add_job("u2", "j2", 90)
    sender = StubEmailSender(raise_for=(boom,))
    result = _make_digest(sender).execute()
    assert result.scanned == 2
    assert result.sent == 1 and result.skipped == 1
    assert sender.sent[0]["email"] == "u2@example.com"


# ------------------------------------------------ ntfy verification stamp

def test_ntfy_test_success_sets_verified(auth_client, stub_notify):
    client, user, _ = auth_client
    assert _profiles.get_profile(user["id"]).ntfy_verified_at is None
    resp = client.post("/api/ntfy/test")
    assert resp.status_code == 200
    assert stub_notify, "test notification was not sent"
    assert _profiles.get_profile(user["id"]).ntfy_verified_at is not None


def test_ntfy_test_failure_leaves_unverified(auth_client, monkeypatch):
    client, user, _ = auth_client
    monkeypatch.setattr(ntfy_notifier, "send_simple",
                        lambda *a, **k: False)
    resp = client.post("/api/ntfy/test")
    assert resp.status_code == 502
    assert _profiles.get_profile(user["id"]).ntfy_verified_at is None


# ------------------------------------------------------- settings save flow

def _profile_payload(email_digest):
    return {
        "notify_threshold": 75, "criteria": "python jobs",
        "effort_prompt": "", "tailor_resume": True, "cover_letter": False,
        "score_with_resume": False, "max_resume_pages": 1,
        "email_digest": email_digest, "active": True,
        "searches": [{"search_term": "python"}],
    }


def test_settings_save_roundtrips_email_digest(auth_client):
    client, user, _ = auth_client
    for sent, stored in ((True, 1), (False, 0), (None, None)):
        resp = client.put("/api/profile", json=_profile_payload(sent))
        assert resp.status_code == 200, resp.text
        assert _profiles.get_profile(user["id"]).email_digest == stored


def test_profile_save_without_email_digest_reads_as_auto(auth_client):
    # older clients (welcome wizard) omit the field entirely
    client, user, _ = auth_client
    payload = _profile_payload(None)
    del payload["email_digest"]
    assert client.put("/api/profile", json=payload).status_code == 200
    assert _profiles.get_profile(user["id"]).email_digest is None


# ----------------------------------------------------------- email content

def test_digest_email_contains_title_and_link(monkeypatch):
    captured = {}

    def fake_send_email(to, subject, html, text=""):
        captured.update(to=to, subject=subject, html=html, text=text)
        return True

    monkeypatch.setattr(resend_email, "send_email", fake_send_email)
    ok = resend_email.send_digest(
        "jane@example.com", "Jane",
        [{"title": "Staff <Engineer>", "company": "Acme & Co",
          "location": "Remote", "url": "https://jobs.example/1", "score": 91}],
        "http://testserver")
    assert ok
    assert captured["subject"] == "Hired Watch: 1 new match"
    assert "Staff &lt;Engineer&gt;" in captured["html"]  # escaped, present
    assert "https://jobs.example/1" in captured["html"]
    assert "91%" in captured["html"]
    assert "http://testserver" in captured["html"]  # dashboard footer link
