"""Unit tests for assist_llm.interview_to_searches — the LLM-output shaping
that turns a plain-language interview into ready-to-tweak search rows.
The model call itself is stubbed; these pin the parse/clamp/drop behavior."""
import json

import pytest

from jobwatch.infrastructure import assist_llm


def _stub_model(monkeypatch, payload):
    monkeypatch.setattr(assist_llm, "openrouter_chat",
                        lambda *a, **k: json.dumps(payload))


def test_parses_and_clamps_searches(monkeypatch):
    _stub_model(monkeypatch, {"searches": [
        {"search_term": "backend engineer", "location": "Denver, CO",
         "is_remote": True, "results_wanted": 999},
        {"search_term": "platform engineer", "results_wanted": 3},
    ]})
    out = assist_llm.interview_to_searches({"role": "backend"}, "u1")
    assert out[0] == {"search_term": "backend engineer", "location": "Denver, CO",
                      "is_remote": True, "results_wanted": 30, "hours_old": 72}
    # results clamped up to the floor, location/remote default when absent
    assert out[1] == {"search_term": "platform engineer", "location": "",
                      "is_remote": False, "results_wanted": 5, "hours_old": 72}


def test_drops_blank_terms_and_caps_count(monkeypatch):
    _stub_model(monkeypatch, {"searches": [{"search_term": "   "}] +
                              [{"search_term": f"role {i}"} for i in range(10)]})
    out = assist_llm.interview_to_searches({"role": "x"}, "u1")
    assert all(s["search_term"].strip() for s in out)
    assert len(out) <= assist_llm.MAX_SEARCHES


def test_raises_when_no_usable_searches(monkeypatch):
    _stub_model(monkeypatch, {"searches": [{"search_term": ""}]})
    with pytest.raises(RuntimeError):
        assist_llm.interview_to_searches({"role": "x"}, "u1")


def test_raises_when_searches_not_a_list(monkeypatch):
    _stub_model(monkeypatch, {"searches": "nope"})
    with pytest.raises(RuntimeError):
        assist_llm.interview_to_searches({"role": "x"}, "u1")
