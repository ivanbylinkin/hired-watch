"""Credit-cap fallback behavior for tailor/cover/assist/resume-convert, and
the config env-alias helper — the ZDR-safe paid fallback that replaced the
old free-tier fallback (see container/config.py's DEFAULT_FALLBACK_MODEL
comment: `:free` models generally have no ZDR endpoint on a ZDR-only
OpenRouter account, so they 402 again instead of degrading).

Scoring's "no fallback at all, raise CreditExhausted" behavior is covered in
test_smoke_scoring.py (the LLM-call layer) and test_poll_cycle.py (the
poller's handling of that exception) instead of here.
"""
import json

import pytest
import responses

from jobwatch.container import config
from jobwatch.domain.errors import CreditExhausted
from jobwatch.infrastructure import tailoring as tailor
from jobwatch.infrastructure.openrouter import credit
from jobwatch.infrastructure.sqlite import connection as db_connection
from jobwatch.infrastructure.sqlite import usage as usage_repo

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
CAPPED_KEY = "user-capped-key"


def _use_capped_key(monkeypatch):
    """Simulate the credit-cap feature being on, with a per-user key
    distinct from the shared OPENROUTER_API_KEY (set to "test-key" by
    tests/conftest.py) so the test can tell the two apart on the wire."""
    monkeypatch.setattr(credit, "ENABLED", True)
    # tailor/cover/assist/convert authenticate with the premium (extras) key;
    # scoring uses the eval key. Patch both so either path yields CAPPED_KEY.
    monkeypatch.setattr(credit, "resolve_key", lambda user_id: CAPPED_KEY)
    monkeypatch.setattr(credit, "resolve_premium_key", lambda user_id: CAPPED_KEY)


def _usage_count(user_id: str, kind: str) -> int:
    with db_connection.conn() as c:
        row = c.execute(
            "SELECT count FROM usage WHERE user_id=? AND day=date('now') AND kind=?",
            (user_id, kind)).fetchone()
        return row["count"] if row else 0


def _chat_response(content: str) -> dict:
    return {"choices": [{"message": {"content": content}}]}


@responses.activate
def test_tailor_falls_back_to_paid_model_on_402(fresh_db, monkeypatch):
    """First attempt (per-user capped key) 402s; the module should retry on
    the shared key with TAILOR_FALLBACK_MODEL and bump a "fallback" usage
    row — not silently reuse the primary model, and not a `:free` model."""
    _use_capped_key(monkeypatch)
    models_tried = []

    def callback(request):
        body = json.loads(request.body)
        models_tried.append(body["model"])
        if request.headers["Authorization"] == f"Bearer {CAPPED_KEY}":
            return (402, {"Content-Type": "application/json"},
                    json.dumps({"error": "insufficient credits"}))
        return (200, {"Content-Type": "application/json"},
                json.dumps(_chat_response("# Tailored resume")))

    responses.add_callback(responses.POST, OPENROUTER_URL, callback=callback)

    result = tailor._call_openrouter("system prompt", "user prompt", "user-1")

    assert result == "# Tailored resume"
    assert len(models_tried) == 2
    assert models_tried[1] == config.TAILOR_FALLBACK_MODEL
    assert models_tried[1] != config.TAILOR_MODEL
    assert not models_tried[1].endswith(":free")
    assert _usage_count("user-1", "fallback") == 1


@responses.activate
def test_tailor_raises_credit_exhausted_once_fallback_cap_spent(fresh_db, monkeypatch):
    """Once FALLBACK_DAILY_LIMIT is already spent for today, a 402 must not
    attempt the shared-key fallback at all — it should raise
    CreditExhausted with a clear, user-facing message instead."""
    _use_capped_key(monkeypatch)
    monkeypatch.setattr(tailor, "FALLBACK_DAILY_LIMIT", 1)
    assert usage_repo.bump_usage("user-1", "fallback", 1) is True  # spends the only slot

    responses.add(responses.POST, OPENROUTER_URL,
                 json={"error": "insufficient credits"}, status=402)

    with pytest.raises(CreditExhausted) as exc_info:
        tailor._call_openrouter("system prompt", "user prompt", "user-1")

    assert "monthly LLM budget reached" in str(exc_info.value)
    # no second (fallback) request went out
    assert len(responses.calls) == 1


@responses.activate
def test_tailor_generate_surfaces_credit_exhausted_as_clean_message(fresh_db, monkeypatch):
    """_generate (the use-case-facing entry point) must turn CreditExhausted
    into a clean (pdf_path=None, message) pair — not a stack-trace-ish
    'LLM call failed: ...' string — since that message is what ends up in
    the "Tailoring FAILED" ntfy push body verbatim."""
    _use_capped_key(monkeypatch)
    monkeypatch.setattr(tailor, "FALLBACK_DAILY_LIMIT", 0)  # never allow a fallback
    monkeypatch.setattr(tailor, "BACKEND", "openrouter")

    responses.add(responses.POST, OPENROUTER_URL,
                 json={"error": "insufficient credits"}, status=402)

    job = {"title": "Backend Engineer", "company": "Acme", "location": "Remote",
          "salary_text": None, "url": "https://example.com/1", "description": "x"}
    md, err = tailor._generate(job, "# resume", max_pages=1, user_id="user-1")

    assert md is None
    assert err == "monthly LLM budget reached — paused until the 1st"
    assert not err.startswith("LLM call failed")


def test_fallback_env_alias_prefers_new_name_then_old_then_default(monkeypatch):
    """config._fallback_env backs SCORER_FALLBACK_MODEL/TAILOR_FALLBACK_MODEL/
    ASSIST_FALLBACK_MODEL, each still honoring the deprecated old
    *_FREE_MODEL env var name when the new one is unset."""
    monkeypatch.delenv("_TEST_NEW", raising=False)
    monkeypatch.delenv("_TEST_OLD", raising=False)

    # neither set -> default
    assert config._fallback_env("_TEST_NEW", "_TEST_OLD", "the-default") == "the-default"

    # only the deprecated old name set -> old value (back-compat)
    monkeypatch.setenv("_TEST_OLD", "old-value")
    assert config._fallback_env("_TEST_NEW", "_TEST_OLD", "the-default") == "old-value"

    # new name set too -> new wins
    monkeypatch.setenv("_TEST_NEW", "new-value")
    assert config._fallback_env("_TEST_NEW", "_TEST_OLD", "the-default") == "new-value"
