"""Smoke test for POST /tailor/{job_id} — the LLM call and the pandoc/
weasyprint render steps in jobwatch/infrastructure/tailoring.py are stubbed
so this runs without those binaries or a real model call, while still
exercising the real HTTP route, background task, db writes, and quota bump.
"""
from jobwatch.infrastructure import tailoring as tailor
from jobwatch.infrastructure.sqlite import connection as db_connection
from jobwatch.infrastructure.sqlite import jobs as jobs_repo
from jobwatch.infrastructure.sqlite import profiles as profiles_repo
from jobwatch.infrastructure.sqlite import tailor_history as tailor_history_repo

JOB = {
    "id": "test:tailor-job-1",
    "site": "indeed",
    "title": "Senior Backend Engineer",
    "company": "Example Corp",
    "location": "Remote",
    "remote": 1,
    "url": "https://example.com/jobs/1",
    "salary_text": "$180k-$210k",
    "description": "Build and operate Python services.",
    "date_posted": "2026-07-01",
}


def _setup_tailorable_job(user_id: str):
    profiles_repo.save_profile(user_id, {
        "notify_threshold": 70,
        "criteria": "backend engineer",
        "effort_prompt": "",
        "tailor_resume": True,
        "cover_letter": False,
        "score_with_resume": False,
        "max_resume_pages": 1,
        "active": True,
        "searches": [],
    })
    profiles_repo.save_resume_md(user_id, "# Jane Doe\n\n## Experience\n- Built things.\n")
    jobs_repo.insert_job(user_id, JOB)


def _stub_generation(monkeypatch):
    def fake_generate(job, resume_text, max_pages, user_id, revision_note=""):
        return "# Jane Doe (tailored)\n\n## Experience\n- Tailored bullet.\n", ""

    def fake_render_pdf(md_path, pdf_path, css_name="resume.css"):
        pdf_path.write_bytes(b"%PDF-1.4 dummy pdf contents")
        return True

    def fake_render_docx(md_path, docx_path):
        docx_path.write_bytes(b"dummy docx contents")
        return True

    monkeypatch.setattr(tailor, "_generate", fake_generate)
    monkeypatch.setattr(tailor, "render_pdf", fake_render_pdf)
    monkeypatch.setattr(tailor, "render_docx", fake_render_docx)


def test_tailor_endpoint_generates_pdf_and_bumps_quota(auth_client, stub_notify, monkeypatch):
    client, user, _password = auth_client
    _setup_tailorable_job(user["id"])
    _stub_generation(monkeypatch)

    resp = client.post(f"/tailor/{JOB['id']}")

    assert resp.status_code == 200
    assert "tailoring started" in resp.text

    # TestClient runs BackgroundTasks synchronously before returning, so the
    # background _run_tailor call has already completed here.
    job = jobs_repo.get_job(user["id"], JOB["id"])
    assert job["tailor_status"] == "done"
    assert job["tailor_file"] is not None
    assert job["tailor_docx_file"] is not None

    history = tailor_history_repo.get_tailor_history(user["id"], [JOB["id"]])
    assert JOB["id"] in history and len(history[JOB["id"]]) == 1

    with db_connection.conn() as c:
        row = c.execute(
            "SELECT count FROM usage WHERE user_id=? AND kind='tailor'",
            (user["id"],),
        ).fetchone()
    assert row is not None and row["count"] == 1

    # one "started" push + two "ready" pushes (pdf, then docx)
    assert len(stub_notify) == 3
    assert "Tailoring resume" in stub_notify[0]["title"]
    assert "Resume ready" in stub_notify[1]["title"]


def test_tailor_endpoint_requires_resume(auth_client, stub_notify):
    client, user, _password = auth_client
    profiles_repo.save_profile(user["id"], {
        "notify_threshold": 70, "criteria": "x", "effort_prompt": "",
        "tailor_resume": True, "cover_letter": False, "score_with_resume": False,
        "max_resume_pages": 1, "active": True, "searches": [],
    })
    jobs_repo.insert_job(user["id"], JOB)

    resp = client.post(f"/tailor/{JOB['id']}")
    assert resp.status_code == 400
    assert "no resume saved" in resp.text


def test_tailor_endpoint_requires_auth(client):
    resp = client.post(f"/tailor/{JOB['id']}")
    assert resp.status_code == 401
