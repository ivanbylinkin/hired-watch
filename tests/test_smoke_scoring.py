"""Unit-level smoke tests for jobwatch/score.py — the OpenRouter HTTP call is
stubbed with `responses` so no real network traffic happens and the parsing +
scoring behavior is locked in. By default (score.TRIAGE_MODEL unset) every
job still gets exactly one full model call — see the cascade tests below for
the opt-in two-tier behavior (score.TRIAGE_MODEL/TRIAGE_CUTOFF/
ESCALATION_MODEL)."""
import json

import pytest
import responses

from jobwatch.domain.errors import CreditExhausted
from jobwatch.infrastructure import scoring_llm as score
from jobwatch.infrastructure.openrouter import credit

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"

CRITERIA = "Senior backend engineer, remote only, Python, no on-call."
EFFORT_PROMPT = "Guess the on-call/pace burden in one short phrase."

JOB = {
    "id": "test:job-1",
    "title": "Senior Backend Engineer",
    "company": "Example Corp",
    "location": "Remote",
    "remote": 1,
    "salary_text": "$180k-$210k",
    "site": "indeed",
    "description": "Build and operate Python services. Fully remote team.",
    "date_posted": "2026-07-01",
}


def _chat_completion(payload: dict) -> dict:
    return {"choices": [{"message": {"content": json.dumps(payload)}}]}


@responses.activate
def test_score_job_parses_fixed_response():
    responses.add(
        responses.POST, OPENROUTER_URL,
        json=_chat_completion({
            "fit_pct": 88,
            "rationale": "Strong match on stack and remote policy.",
            "effort": "low on-call, steady pace",
        }),
        status=200,
    )

    fit, rationale, effort = score.score_job(CRITERIA, EFFORT_PROMPT, JOB)

    assert fit == 88
    assert rationale == "Strong match on stack and remote policy."
    assert effort == "low on-call, steady pace"
    assert len(responses.calls) == 1


@responses.activate
def test_score_job_clamps_out_of_range_fit_pct():
    responses.add(
        responses.POST, OPENROUTER_URL,
        json=_chat_completion({"fit_pct": 140, "rationale": "over", "effort": ""}),
        status=200,
    )
    fit, _rationale, _effort = score.score_job(CRITERIA, EFFORT_PROMPT, JOB)
    assert fit == 100


@responses.activate
def test_score_job_makes_exactly_one_model_call():
    """No triage prefilter anymore — every job is one full-model pass, with the
    resume included when supplied."""
    calls_by_model = []

    def callback(request):
        body = json.loads(request.body)
        calls_by_model.append(body["model"])
        payload = {"fit_pct": 92, "rationale": "confirmed strong fit",
                   "effort": "steady pace"}
        return (200, {"Content-Type": "application/json"},
                json.dumps(_chat_completion(payload)))

    responses.add_callback(responses.POST, OPENROUTER_URL, callback=callback)

    fit, rationale, _effort = score.score_job(
        CRITERIA, EFFORT_PROMPT, JOB, resume_md="# Jane Doe\nPython, Django.")

    assert fit == 92
    assert rationale == "confirmed strong fit"
    assert calls_by_model == [score.OPENROUTER_MODEL]
    assert len(responses.calls) == 1


@responses.activate
def test_scoring_failure_returns_negative_one_without_raising():
    responses.add(responses.POST, OPENROUTER_URL, json={"error": "boom"}, status=500)
    fit, rationale, _effort = score.score_job(CRITERIA, EFFORT_PROMPT, JOB)
    assert fit == -1
    assert "scoring error" in rationale


@responses.activate
def test_cascade_off_by_default_makes_exactly_one_call():
    """score.TRIAGE_MODEL is unset by default — confirm the module default
    actually is off, independent of test_score_job_makes_exactly_one_model_call
    above (which explicitly relies on the same default)."""
    assert not score.TRIAGE_MODEL


@responses.activate
def test_cascade_rejects_obviously_bad_job_with_one_call(monkeypatch):
    monkeypatch.setattr(score, "TRIAGE_MODEL", "cheap/triage-model")
    monkeypatch.setattr(score, "TRIAGE_CUTOFF", 25)
    calls_by_model = []

    def callback(request):
        body = json.loads(request.body)
        calls_by_model.append(body["model"])
        payload = {"fit_pct": 5, "rationale": "clearly irrelevant", "effort": ""}
        return (200, {"Content-Type": "application/json"},
                json.dumps(_chat_completion(payload)))

    responses.add_callback(responses.POST, OPENROUTER_URL, callback=callback)

    fit, rationale, _effort = score.score_job(CRITERIA, EFFORT_PROMPT, JOB)

    assert fit == 5
    assert rationale == "clearly irrelevant"
    assert calls_by_model == ["cheap/triage-model"]
    assert len(responses.calls) == 1


@responses.activate
def test_cascade_escalates_borderline_job_to_stage_two(monkeypatch, caplog):
    monkeypatch.setattr(score, "TRIAGE_MODEL", "cheap/triage-model")
    monkeypatch.setattr(score, "TRIAGE_CUTOFF", 25)
    monkeypatch.setattr(score, "ESCALATION_MODEL", "google/gemini-2.0-flash-001")
    calls_by_model = []

    def callback(request):
        body = json.loads(request.body)
        model = body["model"]
        calls_by_model.append(model)
        if model == "cheap/triage-model":
            payload = {"fit_pct": 30, "rationale": "triage: looks plausible", "effort": ""}
        else:
            payload = {"fit_pct": 85, "rationale": "real: strong match", "effort": "steady pace"}
        return (200, {"Content-Type": "application/json"},
                json.dumps(_chat_completion(payload)))

    responses.add_callback(responses.POST, OPENROUTER_URL, callback=callback)

    with caplog.at_level("INFO", logger="jobwatch.score"):
        fit, rationale, _effort = score.score_job(CRITERIA, EFFORT_PROMPT, JOB)

    # stage 2's score wins, not stage 1's
    assert fit == 85
    assert rationale == "real: strong match"
    assert calls_by_model == ["cheap/triage-model", "google/gemini-2.0-flash-001"]
    assert len(responses.calls) == 2
    # not rejected, so no stage-1-rejection log line
    assert not any("rejected job" in r.message for r in caplog.records)


@responses.activate
def test_cascade_logs_stage_one_rejection(monkeypatch, caplog):
    monkeypatch.setattr(score, "TRIAGE_MODEL", "cheap/triage-model")
    monkeypatch.setattr(score, "TRIAGE_CUTOFF", 25)
    responses.add(
        responses.POST, OPENROUTER_URL,
        json=_chat_completion({"fit_pct": 3, "rationale": "nope", "effort": ""}),
        status=200,
    )

    with caplog.at_level("INFO", logger="jobwatch.score"):
        score.score_job(CRITERIA, EFFORT_PROMPT, JOB, user_id="user-1")

    rejection_logs = [r for r in caplog.records if "rejected job" in r.message]
    assert len(rejection_logs) == 1
    msg = rejection_logs[0].message
    assert "test:job-1" in msg
    assert "Senior Backend Engineer" in msg
    assert "user-1" in msg
    assert "cheap/triage-model" in msg


@responses.activate
def test_score_job_raises_credit_exhausted_on_402_no_fallback(monkeypatch):
    """A per-user OpenRouter key's real credit-cap 402 must not fall back to
    a free-tier model anymore (see container/config.py's ZDR note — a
    free-tier fallback 402s again on a ZDR-only account instead of
    degrading). Scoring should raise domain.errors.CreditExhausted instead,
    with exactly one HTTP call — no fallback attempt on the shared key."""
    monkeypatch.setattr(credit, "ENABLED", True)
    monkeypatch.setattr(credit, "resolve_key", lambda user_id: "user-capped-key")
    responses.add(responses.POST, OPENROUTER_URL,
                  json={"error": "insufficient credits"}, status=402)

    with pytest.raises(CreditExhausted):
        score.score_job(CRITERIA, EFFORT_PROMPT, JOB, user_id="user-1")

    assert len(responses.calls) == 1
    assert responses.calls[0].request.headers["Authorization"] == "Bearer user-capped-key"
