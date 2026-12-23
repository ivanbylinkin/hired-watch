"""Shared pytest fixtures for the jobwatch smoke-test harness.

CRITICAL: several jobwatch modules read os.environ at *import* time
(jobwatch/container/config.py's env reads, resolved at import; SESSION_TTL_DAYS,
DB_PATH, APP_BASE_URL/RESEND_API_KEY, TAILOR_OUTPUT_DIR, NTFY_URL, ...). So
test env vars MUST be set here, at module import time, before anything below
imports `jobwatch.*` — that's why the os.environ calls come before the
`from jobwatch import ...` line rather than in a fixture.
"""
import os
import tempfile
from pathlib import Path

_TMP_ROOT = Path(tempfile.mkdtemp(prefix="jobwatch-test-"))

os.environ.setdefault("JOBWATCH_DB", str(_TMP_ROOT / "session.db"))
os.environ.setdefault("WEBHOOK_TOKEN", "test-invite")
os.environ.setdefault("JOBWATCH_DISABLE_SCHEDULER", "1")
os.environ.setdefault("APP_BASE_URL", "http://testserver")
os.environ.setdefault("EMAIL_DEBUG", "1")
os.environ.setdefault("EMAIL_FROM", "test@example.com")
os.environ.setdefault("TAILOR_OUTPUT_DIR", str(_TMP_ROOT / "tailored"))
os.environ.setdefault("NTFY_URL", "http://ntfy.test")
os.environ.setdefault("OPENROUTER_API_KEY", "test-key")
os.environ.setdefault("RESEND_API_KEY", "")

import pytest
from fastapi.testclient import TestClient

from jobwatch import app as app_module
from jobwatch.infrastructure import ntfy_notifier, resend_email
from jobwatch.infrastructure.sqlite import connection as db_connection
from jobwatch.infrastructure.sqlite import users as users_repo
from jobwatch.presentation.http import _auth

INVITE_CODE = os.environ["WEBHOOK_TOKEN"]


@pytest.fixture(autouse=True)
def _reset_rate_limits():
    """_auth.rate_limited keeps its hit-counts in a module-level dict keyed
    by client host, which persists across tests since it isn't tied to the
    db. Every test uses the same TestClient host, so without this reset the
    in-memory RATE_LIMIT (10 requests/60s per bucket) trips a few tests into
    the run and 429s unrelated later tests."""
    _auth._hits.clear()
    yield
    _auth._hits.clear()


@pytest.fixture()
def fresh_db(tmp_path, monkeypatch):
    """Point the sqlite layer at a brand-new sqlite file for this test only.

    The live path lives on jobwatch.infrastructure.sqlite.connection (conn()
    reads connection.DB_PATH at call time). Every connection is opened fresh
    per call (no cached connection/engine), so repointing the constant and
    re-running init() is sufficient for full test isolation.
    """
    db_path = tmp_path / "test.db"
    monkeypatch.setattr(db_connection, "DB_PATH", str(db_path))
    db_connection.init()
    return db_path


@pytest.fixture()
def sent_emails(monkeypatch):
    """Capture confirm/reset tokens instead of calling out to Resend.

    The auth use cases are wired (jobwatch.container.wiring) against a
    ResendEmailSender instance whose methods call the module-level send_*
    functions in jobwatch.infrastructure.resend_email — patch there so the
    wired use cases are intercepted.
    """
    calls = {"confirm": [], "reset": [], "already_registered": []}

    def fake_confirm(email, raw_token):
        calls["confirm"].append((email, raw_token))
        return True

    def fake_reset(email, raw_token):
        calls["reset"].append((email, raw_token))
        return True

    def fake_already_registered(email):
        calls["already_registered"].append(email)
        return True

    monkeypatch.setattr(resend_email, "send_confirmation", fake_confirm)
    monkeypatch.setattr(resend_email, "send_password_reset", fake_reset)
    monkeypatch.setattr(resend_email, "send_already_registered", fake_already_registered)
    return calls


@pytest.fixture()
def stub_notify(monkeypatch):
    """Record ntfy pushes instead of making real HTTP calls.

    Patched on jobwatch.infrastructure.ntfy_notifier — NtfyNotifier's own
    module globals, which is what the wired use cases (e.g. tailor_resume,
    generate_cover_letter, via the injected Notifier gateway) actually call
    through.
    """
    sent = []

    def fake_send_simple(topic, title, body, click_url=None, attach_url=None,
                         attach_name=None, actions=None):
        sent.append({"topic": topic, "title": title, "message": body,
                    "click_url": click_url, "attach_url": attach_url,
                    "attach_name": attach_name, "actions": actions})
        return True

    monkeypatch.setattr(ntfy_notifier, "send_simple", fake_send_simple)
    return sent


@pytest.fixture()
def client(fresh_db):
    """TestClient with the scheduler disabled (JOBWATCH_DISABLE_SCHEDULER=1)
    and a fresh per-test sqlite db. Cookies persist across requests made on
    the same client instance, matching a real browser session."""
    with TestClient(app_module.app) as c:
        yield c


@pytest.fixture()
def auth_client(client, sent_emails):
    """A client that has signed up, confirmed, and is logged in.

    Returns (client, user_dict, password) — the client's cookie jar already
    carries the session cookie set by /confirm.
    """
    email = "jane@example.com"
    password = "supersecretpassword"
    resp = client.post("/signup", data={
        "display_name": "Jane Doe",
        "email": email,
        "password": password,
        "invite": INVITE_CODE,
    })
    assert resp.status_code == 200, resp.text
    assert sent_emails["confirm"], "signup did not send a confirmation email"
    token = sent_emails["confirm"][-1][1]
    resp = client.get(f"/confirm?token={token}")
    assert resp.status_code == 200, resp.text
    user = users_repo.get_user_by_email(email)
    assert user is not None
    return client, user, password
