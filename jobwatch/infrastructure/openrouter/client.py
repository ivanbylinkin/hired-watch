"""Minimal OpenRouter chat helper for one-off calls (resume import).

score.py and tailor.py keep their own backend plumbing; this exists so new
features don't have to copy the 429-retry dance again.
"""
import logging
import time

import requests

from . import credit
from ...container import config
from ...domain.errors import CreditExhausted
# openrouter/client.py and sqlite/usage.py both live in the infrastructure
# layer — a same-layer import, not a violation of import-linter contract 5
# (infrastructure -> presentation/application/container.wiring is what's
# forbidden). user_id is already threaded through every caller of
# openrouter_chat (assist_llm.py, resume_converter.py), so the fallback-cap
# check lives here rather than being plumbed up into the calling use cases —
# that would just be extra ceremony for the same one bump_usage call.
from ..sqlite import usage as usage_repo

log = logging.getLogger("jobwatch.llm")

FALLBACK_DAILY_LIMIT = config.FALLBACK_DAILY_LIMIT


def openrouter_chat(system: str, user: str, model: str,
                    max_tokens: int = 8192, attempts: int = 3,
                    user_id: str | None = None,
                    free_model: str | None = None) -> str:
    """If user_id is given and the credit-cap feature is on (see credit.py),
    uses that user's per-user capped OpenRouter key — provisioning it now
    if they don't have one yet (raises credit.ProvisioningError, not caught
    here, if that fails: never silently falls back to the shared key for
    that). The ONLY automatic fallback to the shared key is a genuine 402
    (their cap is exhausted) when free_model is given — despite the
    parameter's name (kept for caller back-compat), this must be a real
    paid, ZDR-verified model on a ZDR-only account (see
    config.DEFAULT_FALLBACK_MODEL), not an actual `:free` one. That
    fallback itself costs money on the shared key, so it's rationed per
    user per day (kind="fallback" in the usage table); once that's also
    spent, or when free_model is omitted, a 402 raises
    domain.errors.CreditExhausted instead of falling back. Callers that
    omit user_id, or when the feature is off, just use the shared key
    throughout — today's plain behavior."""
    shared_key = config.OPENROUTER_API_KEY
    # This client serves only the EXTRAS workloads (assist + resume-convert),
    # so it authenticates with the user's premium/extras key — never the eval
    # key. Scoring has its own path (scoring_llm.py) on the eval key.
    api_key = credit.resolve_premium_key(user_id) if user_id else shared_key
    using_capped_key = bool(user_id) and credit.ENABLED
    # Cache breakpoint on the (static) system prompt when enabled — see
    # config.OPENROUTER_CACHE_ENABLED and its ZDR caveat.
    if config.OPENROUTER_CACHE_ENABLED:
        system_msg = {"role": "system", "content": [
            {"type": "text", "text": system,
             "cache_control": {"type": "ephemeral"}}]}
    else:
        system_msg = {"role": "system", "content": system}
    fell_back = False
    # Wall-clock budget across every attempt + backoff sleep. This client runs
    # inline in HTTP requests, so total time must stay under Cloudflare's ~100s
    # edge cap or the user gets a branded 504 instead of a real response/error.
    deadline = time.monotonic() + config.OPENROUTER_TIMEOUT_S
    while True:
        for attempt in range(attempts):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                log.warning("openrouter budget (%.0fs) exhausted before "
                            "attempt %d/%d", config.OPENROUTER_TIMEOUT_S,
                            attempt + 1, attempts)
                break
            r = requests.post(
                "https://openrouter.ai/api/v1/chat/completions",
                headers={"Authorization": f"Bearer {api_key}"},
                json={
                    "model": model,
                    "max_tokens": max_tokens,
                    "messages": [
                        system_msg,
                        {"role": "user", "content": user},
                    ],
                },
                timeout=remaining,
            )
            # 429 = rate limit, 5xx = upstream provider hiccup (free models do
            # this constantly) — both are transient, retry with backoff, but
            # never sleep past the deadline.
            if (r.status_code == 429 or r.status_code >= 500) and attempt < attempts - 1:
                wait = int(r.headers.get("Retry-After", 5 * 2 ** attempt))
                if time.monotonic() + wait >= deadline:
                    log.warning("openrouter %d, but backoff %ds would exceed "
                                "budget — giving up", r.status_code, wait)
                    break
                log.warning("openrouter %d, waiting %ds (attempt %d/%d)",
                            r.status_code, wait, attempt + 1, attempts)
                time.sleep(wait)
                continue
            break
        if using_capped_key and credit.is_exhausted(r) and not fell_back:
            if not free_model:
                raise CreditExhausted(
                    "monthly LLM budget reached — try again after the 1st")
            if not usage_repo.bump_usage(user_id, "fallback", FALLBACK_DAILY_LIMIT):
                raise CreditExhausted(
                    "monthly LLM budget reached — try again after the 1st")
            log.info("user %s hit their OpenRouter credit cap; retrying "
                     "with the fallback model %s", user_id, free_model)
            api_key = shared_key
            model = free_model
            fell_back = True
            continue
        break
    r.raise_for_status()
    msg = r.json()["choices"][0].get("message", {})
    content = (msg.get("content") or "").strip()
    if not content:
        raise RuntimeError("model returned empty content")
    return content
