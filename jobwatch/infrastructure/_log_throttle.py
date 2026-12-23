"""Shared rate limiter for noisy failure logs.

search_runner's circuit breaker only trips on exceptions that propagate out
of a source adapter — but adzuna_source.py and jobspy_source.py both swallow
their own failures (by design: one source's outage must never block the
others), so the breaker never sees them and never opens. Without this, a
single broken upstream (bad API key, scraper blocked, site layout change)
logs an ERROR — and fires a Sentry event via the default LoggingIntegration —
on every search, for every profile, every poll cycle, unthrottled. That is
what burned the whole 5k/mo free Sentry quota in minutes. This caps each
failure class to one log line per `interval_seconds`, mirroring
search_runner._log_breaker_skip's existing per-source cooldown.
"""
import threading
import time

_lock = threading.Lock()
_last_logged: dict[str, float] = {}


def allow(key: str, interval_seconds: float) -> bool:
    """True at most once per `interval_seconds` for a given `key`."""
    now = time.time()
    with _lock:
        if now - _last_logged.get(key, 0.0) < interval_seconds:
            return False
        _last_logged[key] = now
        return True
