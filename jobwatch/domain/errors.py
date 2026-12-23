"""Domain exceptions.

Several of these already exist as module-level exceptions in current code
(auth.NotAuthenticated, score.RateLimited, credit.ProvisioningError). Those
modules can't be touched in this pure-addition step, so these are new,
separate classes with the same names/intent — a later step makes the
sqlite/gateway adapters raise (or the old modules re-export) these instead,
retiring the duplicates.
"""


class DomainError(Exception):
    """Base class for every error raised by the domain/application layers."""


class QuotaExceeded(DomainError):
    """A per-user daily quota (score/tailor/upload) is already spent.

    Mirrors the False return of db.bump_usage — a later use-case layer raises
    this instead of the caller checking a bool, e.g. poller's SCORE_DAILY_LIMIT
    check and app.py's tailor/upload rate limits.
    """


class NotAuthenticated(DomainError):
    """No valid session/action-token for this request.

    Same intent as auth.NotAuthenticated (raised by auth.require_user); kept
    separate here since auth.py isn't touched in this step.
    """


class UserNotFound(DomainError):
    """No user row for the given id/email (db.get_user*/get_session_user
    returning None, promoted to an exception at the use-case boundary)."""


class RateLimited(DomainError):
    """The LLM backend is still rate-limited after retries (e.g. OpenRouter's
    free-tier daily cap). Same intent as score.RateLimited; the poller stops
    scoring for that user this cycle and unscored jobs are retried next cycle.
    """


class CreditExhausted(DomainError):
    """A user's per-user OpenRouter credit cap (see infrastructure/openrouter/
    credit.py) is exhausted for the month, and no further shared-key
    fallback is available or permitted:

    - scoring: never falls back — this is raised straight from the 402, and
      the poller (application/poll_user.py) leaves that user's jobs unscored
      until their cap resets next month.
    - tailor/cover/assist/resume-convert: DO fall back to a shared-key paid
      model first, but that fallback is itself rate-limited by a per-user
      daily counter (config.FALLBACK_DAILY_LIMIT, kind="fallback" in the
      usage table) since it now costs real money on the shared key; this is
      raised only once *that* cap is also spent.
    """


class ProvisioningError(DomainError):
    """Provisioning a user's per-user OpenRouter key failed.

    Same intent as credit.ProvisioningError: deliberately not swallowed —
    callers must not fall back to the shared key when this is raised.
    """


class InvalidInput(DomainError):
    """A use-case received input that fails a domain rule (as opposed to the
    presentation-layer validation pydantic already does in app.py)."""
