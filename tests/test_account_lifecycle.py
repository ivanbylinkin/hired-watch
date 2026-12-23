"""Legal pages, account deletion, and data export.

The deletion test is the most important one in this file (see the Phase D
plan): build a full-fixture account — profile, resume, two jobs with
tailored files on both sides of the "two sources" split (jobs' own
tailor_file/cover_file columns, and a matching tailor_history row for each),
a usage counter, a waitlist entry, and a poll_state status row — delete it,
and assert every one of those rows/files is gone while an untouched second
("control") user's rows survive completely intact.
"""
import io
import zipfile

from jobwatch import application
from jobwatch.container import config, wiring
from jobwatch.infrastructure.sqlite import connection as db_connection
from jobwatch.infrastructure.sqlite import email_tokens as email_tokens_repo
from jobwatch.infrastructure.sqlite import jobs as jobs_repo
from jobwatch.infrastructure.sqlite import poll_state as poll_state_repo
from jobwatch.infrastructure.sqlite import profiles as profiles_repo
from jobwatch.infrastructure.sqlite import tailor_history as tailor_history_repo
from jobwatch.infrastructure.sqlite import usage as usage_repo
from jobwatch.infrastructure.sqlite import users as users_repo
from jobwatch.infrastructure.sqlite import waitlist as waitlist_repo

PASSWORD = "supersecretpassword"


# --------------------------------------------------------------- legal pages

def test_terms_page_renders_and_has_no_dead_placeholders_in_structure(client):
    resp = client.get("/terms")
    assert resp.status_code == 200
    assert "Terms of Service" in resp.text
    assert "/privacy" in resp.text


def test_privacy_page_names_every_subprocessor(client):
    resp = client.get("/privacy")
    assert resp.status_code == 200
    for name in ("Stripe", "Resend", "OpenRouter", "ntfy"):
        assert name in resp.text, f"{name} missing from /privacy"
    assert "zero-data-retention" in resp.text or "ZDR" in resp.text


def test_legal_pages_linked_from_landing_auth_and_dashboard(auth_client):
    client, _user, _pw = auth_client

    dash = client.get("/")
    assert "/terms" in dash.text and "/privacy" in dash.text  # dashboard footer

    client.post("/logout")
    landing = client.get("/")
    assert "/terms" in landing.text and "/privacy" in landing.text  # landing footer

    login = client.get("/login")
    assert "/terms" in login.text and "/privacy" in login.text  # auth page footer


# ----------------------------------------------------------------- fixtures

def _build_full_account(user_id: str, email: str, stub: str) -> dict:
    """Populate every table DeleteAccount/ExportAccount touch for one user,
    including two tailored files reachable via jobs' own file columns *and*
    via a matching tailor_history row (kind='resume' and kind='cover'),
    exercising both filename sources. Returns the on-disk paths written."""
    profiles_repo.save_profile(user_id, {
        "notify_threshold": 70, "criteria": "backend engineer",
        "effort_prompt": "be concise", "tailor_resume": True,
        "cover_letter": True, "score_with_resume": False,
        "max_resume_pages": 1, "active": True,
        "searches": [{"search_term": "python", "location": "Remote"}],
    })
    profiles_repo.save_resume_md(user_id, "# Test Resume\n\n## Experience\n- Did things.\n")

    job1 = {
        "id": f"test:{stub}-job1", "site": "indeed", "title": "Engineer",
        "company": "Acme", "location": "Remote", "remote": 1,
        "url": "https://example.com/1", "salary_text": "$150k",
        "description": "Build things.", "date_posted": "2026-07-01",
    }
    job2 = {
        "id": f"test:{stub}-job2", "site": "linkedin", "title": "SRE",
        "company": "Widgets Inc", "location": "NYC", "remote": 0,
        "url": "https://example.com/2", "salary_text": "$160k",
        "description": "Keep things up.", "date_posted": "2026-07-02",
    }
    jobs_repo.insert_job(user_id, job1)
    jobs_repo.insert_job(user_id, job2)

    config.TAILOR_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    resume_pdf, resume_docx = f"{stub}-resume.pdf", f"{stub}-resume.docx"
    cover_pdf, cover_docx = f"{stub}-cover.pdf", f"{stub}-cover.docx"
    paths = []
    for name, content in ((resume_pdf, b"%PDF resume"), (resume_docx, b"docx resume"),
                          (cover_pdf, b"%PDF cover"), (cover_docx, b"docx cover"),
                          (f"{stub}-resume.md", b"# md source"),
                          (f"{stub}-resume.html", b"<html>source</html>")):
        p = config.TAILOR_OUTPUT_DIR / name
        p.write_bytes(content)
        paths.append(p)

    jobs_repo.set_tailor_status(user_id, job1["id"], "done",
                                filename=resume_pdf, docx_filename=resume_docx)
    tailor_history_repo.add_tailor_result(
        user_id, job1["id"], resume_pdf, resume_docx, kind="resume")

    jobs_repo.set_cover_status(user_id, job2["id"], "done",
                               filename=cover_pdf, docx_filename=cover_docx)
    tailor_history_repo.add_tailor_result(
        user_id, job2["id"], cover_pdf, cover_docx, kind="cover")

    usage_repo.bump_usage(user_id, "tailor", 100)
    usage_repo.bump_usage(user_id, "score", 100)
    waitlist_repo.add(email)
    poll_state_repo.set_user_status(user_id, {"phase": "idle", "new_jobs": 3})

    return {"job1": job1["id"], "job2": job2["id"], "paths": paths}


def _row_counts(user_id: str, email: str) -> dict:
    with db_connection.conn() as c:
        def n(sql, *params):
            return c.execute(sql, params).fetchone()["n"]
        return {
            "users": n("SELECT COUNT(*) AS n FROM users WHERE id=?", user_id),
            "sessions": n("SELECT COUNT(*) AS n FROM sessions WHERE user_id=?", user_id),
            "email_tokens": n("SELECT COUNT(*) AS n FROM email_tokens WHERE user_id=?", user_id),
            "profiles": n("SELECT COUNT(*) AS n FROM profiles WHERE user_id=?", user_id),
            "jobs": n("SELECT COUNT(*) AS n FROM jobs WHERE user_id=?", user_id),
            "usage": n("SELECT COUNT(*) AS n FROM usage WHERE user_id=?", user_id),
            "tailor_history": n("SELECT COUNT(*) AS n FROM tailor_history WHERE user_id=?", user_id),
            "waitlist": n("SELECT COUNT(*) AS n FROM waitlist WHERE email=?", email),
            "poll_state": n("SELECT COUNT(*) AS n FROM poll_state WHERE key=?",
                            f"status:{user_id}"),
        }


# ------------------------------------------------------------ delete_account

def test_delete_account_removes_every_table_and_file_leaves_others_untouched(
        auth_client, monkeypatch):
    client, victim, _pw = auth_client
    victim_id = victim["id"]

    # a second, fully independent account that must survive untouched
    users_repo.create_user("control1", "control@example.com", "hash",
                           "Control", "jw-control1", "control1.tok")
    control = _build_full_account("control1", "control@example.com", "control1")
    control_counts_before = _row_counts("control1", "control@example.com")
    # control1 was inserted directly (not via signup+confirm), so it never
    # earned a sessions or email_tokens row — every table _build_full_account
    # actually populates should still be non-empty.
    for k, v in control_counts_before.items():
        if k not in ("sessions", "email_tokens"):
            assert v > 0, f"expected control1 to have rows in {k}"

    fixture = _build_full_account(victim_id, victim["email"], "victim")
    users_repo.link_stripe(victim_id, "cus_test_1", "sub_test_1")
    users_repo.set_openrouter_key(victim_id, "sk-or-test-key", "hash-test-123")

    before = _row_counts(victim_id, victim["email"])
    assert all(v > 0 for v in before.values())
    for p in fixture["paths"]:
        assert p.exists()

    billing_calls = {"cancel": [], "delete_customer": []}
    monkeypatch.setattr(
        wiring.billing_gateway, "cancel_subscription",
        lambda sub_id, at_period_end=True: billing_calls["cancel"].append(sub_id))
    monkeypatch.setattr(wiring.billing_gateway, "delete_customer",
                        lambda cust_id: billing_calls["delete_customer"].append(cust_id))
    credit_calls = []
    monkeypatch.setattr(wiring.credit_manager, "delete_key",
                        lambda key_hash: credit_calls.append(key_hash))

    # wrong password: nothing is touched
    wrong = client.post("/api/account/delete", json={"password": "not-it"})
    assert wrong.status_code == 403
    assert _row_counts(victim_id, victim["email"]) == before
    assert billing_calls == {"cancel": [], "delete_customer": []}
    assert credit_calls == []

    resp = client.post("/api/account/delete", json={"password": PASSWORD})
    assert resp.status_code == 200
    assert resp.json() == {"deleted": True}

    after = _row_counts(victim_id, victim["email"])
    assert all(v == 0 for v in after.values()), after
    assert users_repo.get_user(victim_id) is None
    for p in fixture["paths"]:
        assert not p.exists(), f"{p} should have been deleted"

    assert billing_calls == {"cancel": ["sub_test_1"], "delete_customer": ["cus_test_1"]}
    assert credit_calls == ["hash-test-123"]

    # session cookie is dead now — the row is gone, not just the response cookie
    status_after = client.get("/status")
    assert status_after.status_code == 401

    # control user's rows and files are completely untouched
    assert _row_counts("control1", "control@example.com") == control_counts_before
    for p in control["paths"]:
        assert p.exists()


def test_delete_account_requires_login(client):
    resp = client.post("/api/account/delete", json={"password": "x"})
    assert resp.status_code == 401


# ----------------------------------------------------------------- export

def test_export_account_zip_contains_data_and_files_without_secrets(auth_client):
    client, user, _pw = auth_client
    fixture = _build_full_account(user["id"], user["email"], "export1")
    users_repo.set_openrouter_key(user["id"], "sk-or-secret-value", "hash-secret-value")

    resp = client.get("/api/account/export")
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "application/zip"
    assert "hired-watch-export.zip" in resp.headers["content-disposition"]

    zf = zipfile.ZipFile(io.BytesIO(resp.content))
    names = zf.namelist()
    assert "data.json" in names
    raw = zf.read("data.json").decode("utf-8")
    assert "password_hash" not in raw
    assert "openrouter" not in raw.lower()
    assert "sk-or-secret-value" not in raw
    assert "action_token" not in raw
    assert user["email"] in raw
    assert fixture["job1"] in raw

    for name in names:
        if name != "data.json":
            assert zf.read(name)  # tailored files actually made it into the zip
    assert any(n.endswith("-resume.pdf") for n in names)
    assert any(n.endswith("-cover.pdf") for n in names)


def test_export_account_rate_limited_to_two_per_day(auth_client):
    client, user, _pw = auth_client
    _build_full_account(user["id"], user["email"], "export2")

    first = client.get("/api/account/export")
    second = client.get("/api/account/export")
    third = client.get("/api/account/export")
    assert first.status_code == 200
    assert second.status_code == 200
    assert third.status_code == 429


def test_export_account_requires_login(client):
    resp = client.get("/api/account/export")
    assert resp.status_code == 401
