"""Per-user OpenRouter credit caps.

Opt-in: unset OPENROUTER_MANAGEMENT_KEY and every call site that uses this
module falls back to the original single shared-key behavior with no
per-user cap — nothing else changes.

When enabled, each user gets up to TWO scoped OpenRouter "Management API"
keys, auto-provisioned on first use, each capped in dollars with an automatic
monthly reset (OpenRouter's own `limit_reset` field — no cron job on our
side): a cheap EVAL key (resolve_key, EVAL_LIMIT) for scoring, and a separate
EXTRAS key (resolve_premium_key, PREMIUM_LIMIT) for tailoring/cover/assist/
import. Splitting them means the expensive extras workload can never exhaust
the budget the cheap evaluations run on, and vice versa.

The shared OPENROUTER_API_KEY is used ONLY in two situations: the feature is
off entirely (ENABLED is False), or a user's per-user key hits its real 402
credit-cap-exhausted response AND the caller has a paid, ZDR-verified
fallback model to degrade to (tailor/cover/assist/resume-convert — see
config.DEFAULT_FALLBACK_MODEL and each *_FALLBACK_MODEL). That fallback is
itself capped (config.FALLBACK_DAILY_LIMIT, kind="fallback" in the usage
table) since it's a real paid model on the shared key, not a free one.
Scoring does not use the shared-key fallback at all: a 402 there raises
domain.errors.CreditExhausted straight away (see infrastructure/
scoring_llm.py) and that user's scoring simply stops until their cap resets.
Any other failure — provisioning failed, the per-user key is otherwise
broken — raises instead of silently using the shared key, so it surfaces as
a real error rather than quietly spending from the shared account.
"""
import logging
import time

import requests

from ...container import config
from ..sqlite import users as users_repo

log = logging.getLogger("jobwatch.credit")

MANAGEMENT_KEY = config.MANAGEMENT_KEY
# Two independent per-user caps: the cheap EVAL key and the expensive EXTRAS
# (premium) key. Splitting them means a user who burns their extras budget on
# tailoring keeps scoring, and vice versa.
EVAL_LIMIT = config.USER_EVAL_CREDIT_LIMIT
PREMIUM_LIMIT = config.USER_PREMIUM_CREDIT_LIMIT
ENABLED = bool(MANAGEMENT_KEY)

# key_info's 5-min TTL cache, keyed by key_hash. Module-level (infrastructure
# state, not a repo/db table) — this whole module is a singleton adapter
# (OpenRouterCreditManager below has no per-instance state of its own), and
# the admin panel is the only caller, hit at most once per page load per
# listed user; a short cache keeps a page refresh from hammering OpenRouter.
_KEY_INFO_TTL = 300.0
_key_info_cache: dict[str, tuple[float, dict | None]] = {}


class ProvisioningError(RuntimeError):
    """A user needs a per-user key and provisioning failed. Deliberately
    not swallowed — callers must not fall back to the shared key for this;
    let it propagate as a real error."""


def is_exhausted(resp: requests.Response) -> bool:
    """True if this response means the calling key just hit its credit limit."""
    return resp.status_code == 402


def _provision(user_id: str, limit: float, name_suffix: str = "") -> dict:
    """Create a scoped OpenRouter key capped at `limit` dollars, resetting
    monthly. Returns {"key": raw_secret, "hash": key_hash} or raises
    ProvisioningError on any failure (network error, bad credentials,
    unexpected response shape). `name_suffix` distinguishes the eval vs
    premium keys in the OpenRouter dashboard.

    OpenRouter's own docs disagree with each other on whether the create
    endpoint takes a trailing slash, so try both — the no-slash form first
    (matches the majority of current doc pages), falling back to the
    slashed form only on a 404 (routing miss), not on other error codes."""
    log.info("provisioning per-user OpenRouter key for %s%s", user_id, name_suffix)
    payload = {"name": f"jobwatch-{user_id}{name_suffix}", "limit": limit,
              "limit_reset": "monthly"}
    headers = {"Authorization": f"Bearer {MANAGEMENT_KEY}"}
    try:
        r = requests.post("https://openrouter.ai/api/v1/keys/",
                          headers=headers, json=payload, timeout=20)
        if r.status_code == 404:
            r = requests.post("https://openrouter.ai/api/v1/keys",
                              headers=headers, json=payload, timeout=20)
        r.raise_for_status()
        body = r.json()
        # The raw secret is top-level, sibling to "data" (which holds only
        # the hash + metadata) — confirmed against a live response:
        # {"data": {"hash": ..., ...}, "key": "sk-or-v1-..."}
        key = body.get("key")
        key_hash = body.get("data", {}).get("hash")
        if not key or not key_hash:
            # Never put the raw body in the exception message — it may
            # contain the actual secret and this gets logged by the caller.
            safe_body = {**body, "key": "<redacted>"} if "key" in body else body
            raise RuntimeError(f"unexpected response shape: {safe_body!r}")
        log.info("provisioned per-user OpenRouter key for %s%s", user_id, name_suffix)
        return {"key": key, "hash": key_hash}
    except Exception as e:
        log.warning("failed to provision OpenRouter key for %s: %s", user_id, e)
        raise ProvisioningError(
            f"failed to provision OpenRouter key for {user_id}: {e}") from e


def _resolve(user_id: str, getter, setter, limit: float, name_suffix: str) -> str:
    """Shared body of resolve_key / resolve_premium_key: return the user's own
    scoped key for this workload, lazily provisioning it (with `limit`) if
    absent. Feature off → the shared key. ProvisioningError propagates."""
    if not ENABLED:
        return config.OPENROUTER_API_KEY
    existing = getter(user_id)
    if existing:
        return existing
    provisioned = _provision(user_id, limit, name_suffix)
    setter(user_id, provisioned["key"], provisioned["hash"])
    return provisioned["key"]


def resolve_key(user_id: str) -> str:
    """The EVAL-workload key a scoring call for this user should authenticate
    with — that user's own cheap-pool capped key (provisioned on first use),
    or the shared key when the feature is off. Raises ProvisioningError (not
    caught here) if provisioning fails; callers must not fall back to the
    shared key on this path."""
    return _resolve(user_id, users_repo.get_openrouter_key,
                    users_repo.set_openrouter_key, EVAL_LIMIT, "")


def resolve_premium_key(user_id: str) -> str:
    """The EXTRAS-workload key (tailoring/cover/assist/import) — that user's
    own premium-pool capped key, kept separate from the eval key so exhausting
    one never blocks the other. Lazily provisioned on first premium-feature
    use (only entitled users reach these call sites, past require_feature)."""
    return _resolve(user_id, users_repo.get_openrouter_premium_key,
                    users_repo.set_openrouter_premium_key, PREMIUM_LIMIT,
                    "-premium")


def delete_key(key_hash: str) -> None:
    """Delete a user's per-user OpenRouter key on the provider side
    (account deletion's external cleanup). No-op — no network call at all —
    when the feature is off or key_hash is empty; the same doc-disagreement
    both slash and no-slash forms exist for _provision's create endpoint
    don't apply here (delete is a straightforward path parameter), so this
    only tries the one form. Raises on a real HTTP failure — DeleteAccount
    wraps this call in its own best-effort try/except."""
    if not ENABLED or not key_hash:
        return
    headers = {"Authorization": f"Bearer {MANAGEMENT_KEY}"}
    r = requests.delete(f"https://openrouter.ai/api/v1/keys/{key_hash}",
                        headers=headers, timeout=20)
    r.raise_for_status()


def key_info(key_hash: str) -> dict | None:
    """Month-to-date {"usage": float, "limit": float} for a per-user key —
    the admin panel's spend column. None (never raises) when the feature is
    off, key_hash is empty, the key is disabled/gone, or the lookup fails
    for any reason — a spend lookup must never break the admin page.

    5-minute TTL cache per key_hash (see module docstring); a cache miss
    costs one GET, so an admin page with many users still makes many calls
    on a cold cache — acceptable at the "no pagination at ~100 users" scale
    this is built for.
    """
    if not ENABLED or not key_hash:
        return None
    now = time.monotonic()
    cached = _key_info_cache.get(key_hash)
    if cached and now - cached[0] < _KEY_INFO_TTL:
        return cached[1]
    headers = {"Authorization": f"Bearer {MANAGEMENT_KEY}"}
    info: dict | None
    try:
        r = requests.get(f"https://openrouter.ai/api/v1/keys/{key_hash}",
                         headers=headers, timeout=10)
        r.raise_for_status()
        data = r.json().get("data", {})
        if data.get("disabled"):
            info = None
        else:
            info = {"usage": float(data.get("usage") or 0.0),
                   "limit": float(data.get("limit") or 0.0)}
    except Exception as e:
        log.warning("key_info lookup failed for key %s: %s", key_hash, e)
        info = None
    _key_info_cache[key_hash] = (now, info)
    return info


class OpenRouterCreditManager:
    """Adapter implementing domain.gateways.CreditManager by delegating to
    the module-level functions above."""

    def resolve_key(self, user_id: str) -> str:
        return resolve_key(user_id)

    def resolve_premium_key(self, user_id: str) -> str:
        return resolve_premium_key(user_id)

    def is_exhausted(self, resp) -> bool:
        return is_exhausted(resp)

    def delete_key(self, key_hash: str) -> None:
        delete_key(key_hash)

    def key_info(self, key_hash: str) -> dict | None:
        return key_info(key_hash)
