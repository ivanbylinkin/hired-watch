"""OpenRouter prompt-caching breakpoints (Workstream E).

Gated behind config.OPENROUTER_CACHE_ENABLED (default off, pending ZDR
verification): when on, the static system prompt carries a cache_control
breakpoint; when off, it's a plain string (byte-identical to before).
"""
from jobwatch.container import config
from jobwatch.infrastructure import scoring_llm


def test_system_message_plain_when_caching_off(monkeypatch):
    monkeypatch.setattr(config, "OPENROUTER_CACHE_ENABLED", False)
    msg = scoring_llm._system_message()
    assert msg["role"] == "system"
    assert isinstance(msg["content"], str)


def test_system_message_has_cache_breakpoint_when_on(monkeypatch):
    monkeypatch.setattr(config, "OPENROUTER_CACHE_ENABLED", True)
    msg = scoring_llm._system_message()
    assert msg["content"][0]["cache_control"] == {"type": "ephemeral"}
    assert msg["content"][0]["text"] == scoring_llm.SYSTEM
