"""All os.environ reads for the whole app, in one place.

Every other jobwatch module imports its settings from here instead of
calling os.environ itself — `from .container import config` (or
`from jobwatch.container import config`), then reference `config.X`.
Modules that use a constant pervasively keep a local alias, e.g.
`OPENROUTER_MODEL = config.OPENROUTER_MODEL`, so downstream references and
test monkeypatching of the *consuming* module's attribute keep working.

This module must import nothing from jobwatch — stdlib only — since it
sits underneath everything else.
"""
import os
from datetime import date
from pathlib import Path

# ------------------------------------------------------------------- auth
SESSION_TTL_DAYS = int(os.environ.get("SESSION_TTL_DAYS", "30"))
WEBHOOK_TOKEN = os.environ.get("WEBHOOK_TOKEN", "")
# Ops-only Bearer token for POST /poll (see poll_routes.py). Falls back to
# WEBHOOK_TOKEN (the invite code) when unset, with a warning logged on each
# such use — that fallback is a one-release transition aid, not a permanent
# feature; set this once billing work removes WEBHOOK_TOKEN as an invite code.
POLL_OPS_TOKEN = os.environ.get("POLL_OPS_TOKEN", "")

# --------------------------------------------------------------- database
# SQLite stays the default backend. Postgres is opt-in: set USE_LEGACY_DB
# to a value that lowercases to "false" AND provide DATABASE_URL. The flip is
# reversible (SQLite data is never touched), so a bad cutover is one env-var
# change away from rollback. See infrastructure/db.py for the dispatch.
DB_PATH = os.environ.get("JOBWATCH_DB", "/data/jobwatch.db")
DATABASE_URL = os.environ.get("DATABASE_URL", "")
USE_LEGACY_DB = os.environ.get("USE_LEGACY_DB", "true").strip().lower() != "false"
# Postgres pool bounds, PER PROCESS. The web image runs UVICORN_WORKERS
# processes, so the real cap on Postgres is UVICORN_WORKERS x PG_POOL_MAX_SIZE
# (+ the worker container's own pool) — keep that product under the Postgres
# server's max_connections (Coolify's default is 100). Inline LLM handlers can
# hold a connection while blocking, so too small a pool serializes requests.
PG_POOL_MIN_SIZE = int(os.environ.get("PG_POOL_MIN_SIZE", "1"))
PG_POOL_MAX_SIZE = int(os.environ.get("PG_POOL_MAX_SIZE", "10"))

# ----------------------------------------------------------------- sentry
# Error tracking only — traces are off (this app doesn't need APM, just
# exception visibility while the billing build is underway). Empty = no-op;
# sentry_sdk is safe to call uninitialized.
SENTRY_DSN = os.environ.get("SENTRY_DSN", "")
# Which deployment errors come from (prod/staging/dev) — lets Sentry filter
# and alert per environment instead of one undifferentiated stream.
SENTRY_ENVIRONMENT = os.environ.get("SENTRY_ENVIRONMENT", "development")
# Ties each error to the exact deploy. Render injects RENDER_GIT_COMMIT; fall
# back to an explicit SENTRY_RELEASE if set. Empty = Sentry infers nothing.
SENTRY_RELEASE = (os.environ.get("SENTRY_RELEASE")
                  or os.environ.get("RENDER_GIT_COMMIT", "")).strip()
# Fraction of error events actually sent (0.0-1.0). Safety net against a
# crash-loop (e.g. the Postgres-pool-exhaustion one db.py's init() retry now
# guards against) burning the whole free-tier event quota in minutes — at
# 0.25, 1 in 4 still gets through, enough to notice and alert on, capped
# damage instead of unbounded. Normal (non-looping) error volume is rare
# enough that this sampling is effectively invisible in day-to-day use.
SENTRY_SAMPLE_RATE = float(os.environ.get("SENTRY_SAMPLE_RATE", "0.25"))

# ----------------------------------------------------------------- emails
RESEND_API_KEY = os.environ.get("RESEND_API_KEY", "")
EMAIL_FROM = os.environ.get("EMAIL_FROM", "")
APP_BASE_URL = (os.environ.get("APP_BASE_URL")
                or os.environ.get("WEBHOOK_BASE_URL", "")).strip().rstrip("/")
if APP_BASE_URL and not APP_BASE_URL.startswith(("http://", "https://")):
    APP_BASE_URL = "https://" + APP_BASE_URL
EMAIL_DEBUG = os.environ.get("EMAIL_DEBUG", "") == "1"

# ---------------------------------------------------- open source / shutdown
# Where the "source" links on the public pages point.
SOURCE_URL = (os.environ.get("SOURCE_URL", "").strip()
              or "https://github.com/ivanbylinkin/hired-watch")
# Last day of service, YYYY-MM-DD (UTC). Unset = not shutting down. See
# container/sunset.py for what it turns off. A malformed date fails at boot.
_sunset = os.environ.get("SUNSET_DATE", "").strip()
SUNSET_DATE = date.fromisoformat(_sunset) if _sunset else None


# ------------------------------------------------------------------ notify
def _base_url(env: str, default: str = "") -> str:
    """Read a base URL from the environment; ntfy rejects scheme-less
    Attach/Actions URLs with 400, so force https:// if the scheme is missing."""
    v = os.environ.get(env, default).strip().rstrip("/")
    if v and not v.startswith(("http://", "https://")):
        v = "https://" + v
    return v


NTFY_URL = _base_url("NTFY_URL", "https://ntfy.sh")
NTFY_TOKEN = os.environ.get("NTFY_TOKEN")            # publish token for self-hosted auth
APP_BASE = _base_url("APP_BASE_URL") or _base_url("WEBHOOK_BASE_URL")

# --------------------------------------------------------------------- app
# Base scheduler tick for the poll cycle. Cadence is per-user now (see below):
# every POLL_MINUTES the cycle wakes, but each user is only actually polled
# once their own computed interval has elapsed since their last poll. So this
# is the *finest* cadence any user can get — it must be <= 1440/POLL_MAX_PER_DAY.
POLL_MINUTES = int(os.environ.get("POLL_MINUTES", "120"))
# Per-user dynamic cadence: aim to surface ~POLL_TARGET_JOBS_PER_DAY jobs/day
# per user by polling more often when they request few jobs/poll, tapering to
# POLL_MIN_PER_DAY as they add search terms / raise results_wanted. Never below
# POLL_MIN_PER_DAY, never above POLL_MAX_PER_DAY. See domain/poll_schedule.py.
# Frequency mainly lowers latency-to-new-postings; a narrow search returns a
# bounded set, so the target is best-effort, not a volume guarantee.
# polls_per_day = clamp(ceil(target/per_poll), min, max), and per_poll =
# min(sum(results_wanted), JOBS_PER_POLL_CAP). At target=600, cap=250: a
# heavy searcher maxing the cap (per_poll=250) still gets ceil(600/250)=3/day
# — the floor of 2 is a safety bound, not something most users hit; a light
# searcher (per_poll=75) gets ceil(600/75)=8/day, the new ceiling. Higher
# target = more polls/day for light searches = more eval-key spend; tune
# against the per-user monthly budget.
POLL_TARGET_JOBS_PER_DAY = int(os.environ.get("POLL_TARGET_JOBS_PER_DAY", "600"))
POLL_MIN_PER_DAY = int(os.environ.get("POLL_MIN_PER_DAY", "2"))
POLL_MAX_PER_DAY = int(os.environ.get("POLL_MAX_PER_DAY", "8"))
# Per-user entitlement cache TTL (seconds). Billing-on, the poll due-gate
# resolves every pollable user's entitlement on every wake — a users-table read
# per user per tick. This caches the resolved entitlement so that collapses to
# one read per user per TTL; plan/tier writes invalidate it immediately (see
# application/get_entitlement.py), so the TTL is only a backstop, not the
# freshness mechanism. 0 disables caching (billing-off ignores it entirely).
ENTITLEMENT_CACHE_TTL_SECONDS = int(
    os.environ.get("ENTITLEMENT_CACHE_TTL_SECONDS", "900"))
# UTC hour (0-23) the daily email digest of new matches runs at
# (application/send_daily_digests.py, cron-scheduled by
# infrastructure/apscheduler_runner.py). -1 disables the digest job entirely.
DIGEST_HOUR_UTC = int(os.environ.get("DIGEST_HOUR_UTC", "13"))
# UTC hour (0-23) the weekly operator email of new beta signups runs at,
# every Monday (application/send_weekly_signup_digest.py, cron-scheduled by
# infrastructure/apscheduler_runner.py). -1 disables it, same convention as
# DIGEST_HOUR_UTC.
WEEKLY_SIGNUPS_HOUR_UTC = int(os.environ.get("WEEKLY_SIGNUPS_HOUR_UTC", "14"))
# UTC hour (0-23) the daily engagement-nudge sweep runs at — a reminder to
# waitlist invitees who never signed up, and to signed-up users stuck before
# criteria/searches are set (application/send_engagement_nudges.py,
# cron-scheduled by infrastructure/apscheduler_runner.py). -1 disables the
# automatic cron entirely, same convention as DIGEST_HOUR_UTC — the DEFAULT
# during beta, so nothing goes out unless an admin clicks "Send nudges now"
# on /admin (POST /admin/nudges/run) or hits the POST /ops/engagement-nudges
# escape hatch. Set a real hour once the copy/cadence has been reviewed live.
ENGAGEMENT_NUDGE_HOUR_UTC = int(os.environ.get("ENGAGEMENT_NUDGE_HOUR_UTC", "-1"))
# Days to wait before nudging — long enough that a genuinely-busy person
# isn't nudged the same day they were invited/signed up.
ENGAGEMENT_NUDGE_AFTER_DAYS = int(os.environ.get("ENGAGEMENT_NUDGE_AFTER_DAYS", "3"))
NTFY_PUBLIC_URL = os.environ.get("NTFY_PUBLIC_URL", "").strip().rstrip("/")
# Per-user MONTHLY quotas for the LLM tools — wiring.py folds these into the
# per-tier limit dicts (container.wiring.TIER_LIMITS). All are metered monthly
# (infrastructure/sqlite/usage.py bump_usage_monthly), replacing the old daily
# caps, so a single monthly ceiling bounds cost per kind.
#
# `tailor` is the SHARED document counter — both tailored resume PDFs and cover
# letters draw from it (150 Premium / 10 Basic is the combined budget). Cover
# is a separate capability flag (may generate at all), not its own count.
TAILOR_MONTHLY_BASIC = int(os.environ.get("TAILOR_MONTHLY_BASIC", "10"))
TAILOR_MONTHLY_PREMIUM = int(os.environ.get("TAILOR_MONTHLY_PREMIUM", "150"))
# "Improve With AI" (improve existing criteria/resume) — the real paid assist,
# Premium only.
IMPROVE_MONTHLY_PREMIUM = int(os.environ.get("IMPROVE_MONTHLY_PREMIUM", "100"))
# Onboarding (interview→draft) and resume import are available to ALL tiers —
# these caps are anti-abuse hard stops, not differentiators: generous enough
# that a real user (who onboards once or twice) never notices, but a scripted
# abuser hits a wall. Flat across tiers.
ONBOARD_MONTHLY = int(os.environ.get("ONBOARD_MONTHLY", "30"))
UPLOAD_MONTHLY = int(os.environ.get("UPLOAD_MONTHLY", "30"))
# Per-tier MONTHLY evaluation (job-scoring) caps — the headline plan limit.
# Metered by bump_usage_monthly (kind "score"), checked in poll_user.py before
# the daily safety cap (SCORE_DAILY_LIMIT) below.
FREE_SCORE_MONTHLY = int(os.environ.get("FREE_SCORE_MONTHLY", "1000"))
BASIC_SCORE_MONTHLY = int(os.environ.get("BASIC_SCORE_MONTHLY", "30000"))
PREMIUM_SCORE_MONTHLY = int(os.environ.get("PREMIUM_SCORE_MONTHLY", "50000"))
# Truthy only for explicit yes-values. Guards the footgun where a bare
# os.environ.get() treats "0"/"false" (non-empty strings) as True and would
# silently disable the scheduler.
DISABLE_SCHEDULER = (
    os.environ.get("JOBWATCH_DISABLE_SCHEDULER", "").strip().lower()
    in {"1", "true", "yes", "on"})
# secure cookies only when the app is actually served over https (prod);
# plain http in local dev would silently drop them
COOKIE_SECURE = APP_BASE_URL.startswith("https://")

# ----------------------------------------------------------------- poller
# Per-user daily scoring cap. Bounds what one account can spend of the shared
# LLM budget; jobs over the cap stay unscored and are retried next cycle/day.
SCORE_DAILY_LIMIT = int(os.environ.get("SCORE_DAILY_LIMIT", "3000"))
# Soft per-poll cap, applied twice: scraping stops starting new searches
# once a poll has collected this many new jobs (the round-robin scrape_cursor
# resumes the remaining searches next poll), and at most this many jobs are
# scored per poll (overflow stays score NULL and is retried next cycle).
JOBS_PER_POLL_CAP = int(os.environ.get("JOBS_PER_POLL_CAP", "250"))
# How many users' poll pipelines (scrape+score+notify) run concurrently.
POLL_CONCURRENCY = int(os.environ.get("POLL_CONCURRENCY", "10"))

# ----------------------------------------------------------------- scrape
SITES = [s.strip() for s in (os.environ.get("JOBSPY_SITES")
                             or "linkedin,indeed").split(",") if s.strip()]
REDIS_URL = os.environ.get("REDIS_URL", "")
SCRAPE_CACHE_TTL_SECONDS = int(os.environ.get("SCRAPE_CACHE_TTL_SECONDS", "86400"))
SCRAPE_CONCURRENCY = int(os.environ.get("SCRAPE_CONCURRENCY", "5"))
# Backfill depth: when a fresh scrape's first page is mostly jobs the user has
# already seen, keep paging (via each source's offset) until we've collected
# results_wanted NEW jobs or hit this many pages. Bounds board load / ban risk
# and scrape cost — each page is a full scrape (LinkedIn also fetches every
# result's description), so 1 page == today's behavior, and the default 3
# caps a single search at ~3x results_wanted raw postings per poll. Raising it
# digs deeper for unique jobs at the cost of more requests per poll.
SCRAPE_MAX_PAGES = int(os.environ.get("SCRAPE_MAX_PAGES", "3"))

# ----------------------------------------------------------------- sources
# Adzuna (https://developer.adzuna.com) — official job-search API, free
# tier ~250 calls/day. Empty (default) = feature off entirely: no signup
# required, deployments behave exactly as before this existed (JobSpy only).
ADZUNA_APP_ID = os.environ.get("ADZUNA_APP_ID", "")
ADZUNA_APP_KEY = os.environ.get("ADZUNA_APP_KEY", "")


def _default_job_sources(app_id: str, app_key: str) -> str:
    """Adzuna is only usable once both keys are set, so it's only the
    default primary source in that case — a deployment that never
    configures Adzuna keeps today's JobSpy-only behavior with zero env
    changes. Split out as its own function (rather than inlined into the
    JOB_SOURCES read below) so tests can exercise the default-selection
    logic directly without reloading this env-read-at-import module."""
    return "adzuna,jobspy" if (app_id and app_key) else "jobspy"


# search_runner.py iterates these in order, official API first when
# configured — see infrastructure/search_runner.py + container/wiring.py's
# source registry. Unknown/unbuildable entries (e.g. "adzuna" listed here
# without keys set) are skipped with a warning at wiring time, not here.
JOB_SOURCES = [s.strip() for s in os.environ.get(
    "JOB_SOURCES", _default_job_sources(ADZUNA_APP_ID, ADZUNA_APP_KEY)
).split(",") if s.strip()]
# Per-source circuit breaker (search_runner.py): this many consecutive
# failures from one source trips it open for SCRAPE_BREAKER_COOLDOWN_MIN
# minutes (skipped entirely, logged once), so a source that's down doesn't
# eat a multi-second timeout on every single search of every poll cycle. A
# later success resets the counter.
SCRAPE_BREAKER_THRESHOLD = int(os.environ.get("SCRAPE_BREAKER_THRESHOLD", "3"))
SCRAPE_BREAKER_COOLDOWN_MIN = int(os.environ.get("SCRAPE_BREAKER_COOLDOWN_MIN", "60"))

# OpenRouter prompt caching. When on, we add Anthropic-style
# `cache_control: {"type": "ephemeral"}` breakpoints to the large static system
# prompts so repeated calls (esp. the many evals per poll cycle, which share an
# identical system prompt) bill the cached-input rate. DEFAULT OFF: the account
# is ZDR-only and OpenRouter's docs don't confirm caching is permitted under a
# zero-data-retention policy — enable only after verifying that with OpenRouter.
# Providers that cache automatically (OpenAI/Gemini/Moonshot/DeepSeek) do so
# regardless; this flag only controls the explicit breakpoints we send.
OPENROUTER_CACHE_ENABLED = (
    os.environ.get("OPENROUTER_CACHE_ENABLED", "").strip().lower()
    in {"1", "true", "yes", "on"})

# ---------------------------------------------------------------- timeouts
# Wall-clock ceiling for a single openrouter_chat() call (read timeout + all
# retries + backoff sleeps combined). This client runs INLINE in HTTP requests
# (assist / resume-convert / the /profile LLM tools), so its old worst case of
# ~3x180s + backoff (~9 min) guaranteed a Cloudflare-branded 504 (edge cap is a
# fixed ~100s on Free/Pro). Kept under that so a slow model returns a clean
# error to the user, and the worker thread it occupies frees quickly.
OPENROUTER_TIMEOUT_S = float(os.environ.get("OPENROUTER_TIMEOUT_S", "80"))

# Hard ceiling on any single HTTP request before the app returns 504 itself
# (request-timeout middleware in app.py). Sits just under Cloudflare's ~100s
# edge cap so the ORIGIN — not Cloudflare — produces the timeout, with a clear
# message, and no request silently rides past the edge into a branded 504.
# 0 disables the guard.
REQUEST_TIMEOUT_S = float(os.environ.get("REQUEST_TIMEOUT_S", "92"))

# ------------------------------------------------------------------ credit
MANAGEMENT_KEY = os.environ.get("OPENROUTER_MANAGEMENT_KEY", "")
# Per-user OpenRouter spend is split across TWO scoped keys so the expensive
# extras (tailoring/cover/assist/import) can never starve the cheap evaluation
# workload — a user who burns their extras budget keeps scoring, and vice
# versa. Both are dollar backstops that sit ABOVE the in-app monthly count caps
# (the real limiter); tune from real spend. USER_MONTHLY_CREDIT_LIMIT is still
# read as a back-compat default for both if the split vars are unset.
_LEGACY_CREDIT_LIMIT = os.environ.get("USER_MONTHLY_CREDIT_LIMIT", "5.00")
USER_EVAL_CREDIT_LIMIT = float(
    os.environ.get("USER_EVAL_CREDIT_LIMIT", "3.00"))
USER_PREMIUM_CREDIT_LIMIT = float(
    os.environ.get("USER_PREMIUM_CREDIT_LIMIT", _LEGACY_CREDIT_LIMIT))
# Shared default for every workload's *_FALLBACK_MODEL env var below.
#
# NOT a `:free` model. The operator's OpenRouter account enforces zero-data-
# retention (ZDR) account-wide, and `:free` models generally have no ZDR
# endpoint — OpenRouter's router then has nowhere allowed to send the
# request ("no allowed providers"), so a free-model fallback 402s again
# instead of degrading. This model was verified via
# `curl https://openrouter.ai/api/v1/endpoints/zdr` (no auth needed, public
# endpoint) to have 11 independent ZDR-compliant provider endpoints as of
# 2026-07 — re-run that check if this ever needs to change, and prefer a
# model with several ZDR providers (redundancy) over a single-provider one.
DEFAULT_FALLBACK_MODEL = "meta-llama/llama-3.3-70b-instruct"
# The single shared OpenRouter key, used when the per-user credit-cap
# feature is off, or (tailor/assist/resume-convert only — scoring no longer
# does this, see SCORER_FALLBACK_MODEL below) as the fallback once a user's
# own capped key is exhausted (see credit.py).
OPENROUTER_API_KEY = os.environ.get("OPENROUTER_API_KEY", "")


def _fallback_env(new_name: str, old_name: str, default: str) -> str:
    """Read new_name; if unset, fall back to the deprecated old_name (a
    former `*_FREE_MODEL` env var), then default. Silent — this module has
    no logger (see module docstring) — so the deprecation is noted in
    README.md's env table instead of logged."""
    v = os.environ.get(new_name)
    if v is not None:
        return v
    return os.environ.get(old_name, default)


# Per-user daily cap on shared-key fallback generations (tailor/cover/
# assist/resume-convert). The fallback model is a real paid model now (not
# `:free`), so an exhausted user's traffic still costs money on the shared
# key once it falls back — this bounds that cost the same way the other
# *_DAILY_LIMIT quotas bound abuse. Scoring has no fallback at all anymore
# (see SCORER_FALLBACK_MODEL) so this limit doesn't apply there.
FALLBACK_DAILY_LIMIT = int(os.environ.get("FALLBACK_DAILY_LIMIT", "5"))

# ------------------------------------------------------------------- score
SHARED_KEY_RATE_LIMIT_PER_MIN = int(os.environ.get("SHARED_KEY_RATE_LIMIT_PER_MIN", "20"))
SCORER_BACKEND = os.environ.get("SCORER_BACKEND", "openrouter").lower()
OPENROUTER_MODEL = os.environ.get("OPENROUTER_MODEL", "google/gemma-4-26b-a4b-it")
# Historical: used to fall back to the shared key once a user's per-user
# OpenRouter credit cap hit 402. Scoring no longer falls back at all (see
# infrastructure/scoring_llm.py — it raises domain.errors.CreditExhausted
# instead, so scoring simply stops for that user until their cap resets);
# this constant is kept defined only so the *_FALLBACK_MODEL naming stays
# uniform across workloads and any future reintroduction has a slot ready.
SCORER_FALLBACK_MODEL = _fallback_env(
    "SCORER_FALLBACK_MODEL", "SCORER_FREE_MODEL", DEFAULT_FALLBACK_MODEL)
ANTHROPIC_SCORER_MODEL = os.environ.get("ANTHROPIC_SCORER_MODEL", "claude-haiku-4-5")
CLAUDE_BIN = os.environ.get("CLAUDE_BIN", "claude")

# --- optional two-tier scoring cascade (openrouter backend only) ---------
# History: a similar cascade (SCORER_TRIAGE_MODEL/SCORER_TRIAGE_CUTOFF) was
# removed 2026-07-24 because a small triage model (llama-3.1-8b) silently,
# permanently rejected a nuanced-but-good posting below a cutoff of 40 — see
# CHANGELOG.md. This is reject-only and logged: stage 1 only finalizes a
# REJECTION when fit_pct < SCORER_TRIAGE_CUTOFF; every other outcome —
# including anything ambiguous or borderline — escalates to
# SCORER_ESCALATION_MODEL for the real score. Empty SCORER_TRIAGE_MODEL
# (default) = cascade off, identical to today's single-pass behavior.
SCORER_TRIAGE_MODEL = os.environ.get("SCORER_TRIAGE_MODEL", "")
# Reject-only threshold for the triage pass. Re-tune from observed
# stage-1-reject logs, not blindly — this is the exact knob that caused the
# 2026-07-24 false-negative bug at a value of 40.
SCORER_TRIAGE_CUTOFF = int(os.environ.get("SCORER_TRIAGE_CUTOFF", "25"))
# Model that produces the FINAL fit_pct for anything stage 1 didn't clearly
# reject. Defaults to OPENROUTER_MODEL itself (today's single-pass model) so
# escalated jobs are scored exactly as they are today; override
# independently only if you want a different model for the real pass. Must
# be ZDR-compliant on this account (verify before deploy with
# `curl https://openrouter.ai/api/v1/endpoints/zdr`, the provider set
# shifts over time).
SCORER_ESCALATION_MODEL = os.environ.get(
    "SCORER_ESCALATION_MODEL", OPENROUTER_MODEL)
# Reasoning models spend output tokens "thinking" before the JSON appears,
# so this needs headroom. 1500 is comfortable for non-reasoning models and
# survivable for reasoning ones.
SCORER_MAX_TOKENS = int(os.environ.get("SCORER_MAX_TOKENS", "1500"))
# --- spend controls (openrouter backend) ---------------------------------
SCORER_RESUME_MAX_CHARS = int(os.environ.get("SCORER_RESUME_MAX_CHARS", "6000"))
SCORER_DESC_MAX_CHARS = int(os.environ.get("SCORER_DESC_MAX_CHARS", "8000"))

# -------------------------------------------------------- location lookup
# Powers the search-location autocomplete via Photon (komoot's OSM geocoder,
# no API key). Set LOCATION_AUTOCOMPLETE=false to keep a deployment fully
# offline — the UI then falls back to a built-in static city list.
LOCATION_AUTOCOMPLETE = os.environ.get(
    "LOCATION_AUTOCOMPLETE", "true").strip().lower() != "false"
PHOTON_URL = os.environ.get("PHOTON_URL", "https://photon.komoot.io/api/")

# ------------------------------------------------------------------ tailor
TAILOR_OUTPUT_DIR = Path(os.environ.get("TAILOR_OUTPUT_DIR", "/data/tailored"))

# Where tailored docs durably live. "local" = TAILOR_OUTPUT_DIR is the store
# (the pre-R2 behavior — files sit on the mounted volume). "r2" = Cloudflare
# R2 (S3-compatible) is the source of truth; TAILOR_OUTPUT_DIR becomes an
# ephemeral render/serve cache, so a host migration no longer strands files.
DOC_STORE_BACKEND = os.environ.get("DOC_STORE_BACKEND", "local").strip().lower()
# R2 (only read when DOC_STORE_BACKEND=r2). Endpoint is the S3 API URL,
# e.g. https://<accountid>.r2.cloudflarestorage.com — R2 ignores region, so
# we send the S3 client the fixed "auto".
R2_BUCKET = os.environ.get("R2_BUCKET", "")
R2_ENDPOINT_URL = os.environ.get("R2_ENDPOINT_URL", "")
R2_ACCESS_KEY_ID = os.environ.get("R2_ACCESS_KEY_ID", "")
R2_SECRET_ACCESS_KEY = os.environ.get("R2_SECRET_ACCESS_KEY", "")
# Key prefix inside the bucket, so one bucket can hold other things too.
R2_PREFIX = os.environ.get("R2_PREFIX", "tailored/").strip()
TAILOR_BACKEND = os.environ.get("TAILOR_BACKEND", "anthropic").lower()
# Default models per backend — override with TAILOR_MODEL
_TAILOR_DEFAULT_MODELS = {
    "anthropic": "claude-opus-4-8",
    "openrouter": "moonshotai/kimi-k2",
}
TAILOR_MODEL = os.environ.get(
    "TAILOR_MODEL", _TAILOR_DEFAULT_MODELS.get(TAILOR_BACKEND, "claude-opus-4-8"))
# Used once a user's per-user OpenRouter credit cap is hit (see credit.py) —
# only relevant when TAILOR_BACKEND=openrouter. Gated by FALLBACK_DAILY_LIMIT
# (a real paid model, not `:free` — see DEFAULT_FALLBACK_MODEL above).
TAILOR_FALLBACK_MODEL = _fallback_env(
    "TAILOR_FALLBACK_MODEL", "TAILOR_FREE_MODEL", DEFAULT_FALLBACK_MODEL)

# -------------------------------------------------------------------- ATS
# Deterministic (no-LLM) applicant-tracking-system check run on every tailored
# resume — see infrastructure/ats_check.py. Scores 0-100 on contact
# parseability, standard section headings, JD keyword coverage, and absence of
# ATS-hostile constructs. A score below ATS_MIN_SCORE whose deficits are
# fixable by regeneration (missing sections/keywords present in the master
# resume, or tables/images/HTML to strip) triggers up to ATS_MAX_RETRIES
# re-generations with the gaps fed back as a revision note. Unfixable deficits
# (missing contact the master lacks, an unextractable PDF) are reported but
# never drive a retry. Retries share the same LLM budget as tailoring, so the
# retry ceiling is intentionally low.
ATS_ENABLED = (
    os.environ.get("ATS_ENABLED", "true").strip().lower()
    not in {"0", "false", "no", "off"})
ATS_MIN_SCORE = int(os.environ.get("ATS_MIN_SCORE", "75"))
ATS_MAX_RETRIES = int(os.environ.get("ATS_MAX_RETRIES", "1"))

# ------------------------------------------------------------------ assist
ASSIST_MODEL = os.environ.get("ASSIST_MODEL", "google/gemma-4-26b-a4b-it")
# Used once a user's per-user OpenRouter credit cap is hit (see credit.py).
# Gated by FALLBACK_DAILY_LIMIT.
ASSIST_FALLBACK_MODEL = _fallback_env(
    "ASSIST_FALLBACK_MODEL", "ASSIST_FREE_MODEL", DEFAULT_FALLBACK_MODEL)

# ------------------------------------------------------------ resume_import
# No longer defaults to a `:free` model (see DEFAULT_FALLBACK_MODEL above) —
# this is both the primary and, on a per-user credit-cap 402, the
# shared-key fallback model for resume conversion (gated by
# FALLBACK_DAILY_LIMIT same as the other fallbacks).
RESUME_CONVERT_MODEL = os.environ.get("RESUME_CONVERT_MODEL", DEFAULT_FALLBACK_MODEL)

# ------------------------------------------------------------------ launch
# Public-beta account cap. 0 (default) = off: signup behaves exactly as
# before. >0: once the users table holds this many accounts, new signups
# require a single-use waitlist invite token (see application/sign_up.py and
# invite_from_waitlist.py) and the landing/signup pages switch to waitlist
# capture.
BETA_USER_CAP = int(os.environ.get("BETA_USER_CAP", "0"))
# "invite" (default) keeps today's behavior everywhere it's unset: WEBHOOK_TOKEN
# is required at signup, no ToS checkbox, no disposable-email check — existing
# household deployments (and the existing test suite) stay byte-identical.
# "waitlist" is the go-forward public mode: no shared code — every signup needs
# a per-user single-use invite token (issued by InviteFromWaitlist and emailed
# as a /signup?invite_token=... link), redeemed once against the invitee's
# email. Visitors with no token get the waitlist capture page. Disposable
# addresses are rejected and a ToS checkbox is required (like "open").
# "open" is fully public: the invite code is dropped from the form and the
# check (BETA_USER_CAP/waitlist from above still apply unchanged),
# disposable-email addresses are rejected, a ToS checkbox is required, and
# the per-IP daily signup cap below is enforced.
SIGNUP_MODE = os.environ.get("SIGNUP_MODE", "invite").strip().lower()
# Durable daily caps (infrastructure.sqlite.rate_events), a backstop behind
# the in-memory per-IP burst limiter in presentation/http/_auth.py — that
# limiter resets on restart and doesn't hold across workers; these do.
SIGNUPS_PER_IP_PER_DAY = int(os.environ.get("SIGNUPS_PER_IP_PER_DAY", "3"))
# Site-wide feedback widget (presentation/html/templates.py's page() shell,
# POST /api/feedback) — reachable while logged out, so it gets the same
# durable per-IP daily cap as signup, plus the plain length cap below (no
# LLM involved here, just bounding what lands in the feedback table/inbox).
FEEDBACK_PER_IP_PER_DAY = int(os.environ.get("FEEDBACK_PER_IP_PER_DAY", "20"))
FEEDBACK_MESSAGE_MAX_CHARS = int(os.environ.get("FEEDBACK_MESSAGE_MAX_CHARS", "4000"))
EMAILS_PER_ADDRESS_PER_DAY = int(os.environ.get("EMAILS_PER_ADDRESS_PER_DAY", "5"))
# Cloudflare Turnstile (presentation/http/_shared.py's turnstile_ok). Empty
# site/secret key = disabled entirely (no widget rendered, no verification
# call made) — the default, and what every household deployment keeps.
TURNSTILE_SITE_KEY = os.environ.get("TURNSTILE_SITE_KEY", "")
TURNSTILE_SECRET_KEY = os.environ.get("TURNSTILE_SECRET_KEY", "")

# ----------------------------------------------------------------- billing
STRIPE_SECRET_KEY = os.environ.get("STRIPE_SECRET_KEY", "")
STRIPE_WEBHOOK_SECRET = os.environ.get("STRIPE_WEBHOOK_SECRET", "")
# One Stripe price per paid tier. STRIPE_TIER_PRICES maps tier name -> price id
# (consumed by StripeBillingGateway for checkout + tier switches); STRIPE_PRICE_TO_TIER
# is its reverse, so a subscription webhook can derive the tier from the price
# on the subscription's line item (application/handle_stripe_event.py).
STRIPE_PRICE_ID_BASIC = os.environ.get("STRIPE_PRICE_ID_BASIC", "")
STRIPE_PRICE_ID_PREMIUM = os.environ.get("STRIPE_PRICE_ID_PREMIUM", "")
STRIPE_TIER_PRICES = {
    "basic": STRIPE_PRICE_ID_BASIC,
    "premium": STRIPE_PRICE_ID_PREMIUM,
}
STRIPE_PRICE_TO_TIER = {
    price_id: tier for tier, price_id in STRIPE_TIER_PRICES.items() if price_id
}
TRIAL_DAYS = int(os.environ.get("TRIAL_DAYS", "7"))
# Display-only price copy for the conversion UI (pricing page, plan cards,
# trial/lockout banners). The authoritative amounts live in Stripe on the
# per-tier prices above — these are purely what the marketing surfaces render,
# so they must be kept in sync with the Stripe prices by hand.
PLAN_PRICE_BASIC_DISPLAY = os.environ.get("PLAN_PRICE_BASIC_DISPLAY", "$3")
PLAN_PRICE_PREMIUM_DISPLAY = os.environ.get("PLAN_PRICE_PREMIUM_DISPLAY", "$9")
PLAN_PRICE_PERIOD = os.environ.get("PLAN_PRICE_PERIOD", "month")
# Numeric monthly price per paid tier, in dollars — the revenue side of the
# admin panel's margin figures (application/list_users_admin.py). Kept separate
# from the *_DISPLAY strings above because those carry a "$"/copy and this needs
# to be arithmetic. Keep in sync with the Stripe prices by hand, same as
# the display copy.
PLAN_PRICE_BASIC = float(os.environ.get("PLAN_PRICE_BASIC", "3"))
PLAN_PRICE_PREMIUM = float(os.environ.get("PLAN_PRICE_PREMIUM", "9"))
# tier name -> monthly $ (free/trial/comped earn nothing). Consumed by
# ListUsersAdmin to turn a user's plan into monthly/lifetime revenue.
PLAN_MONTHLY_PRICE = {"basic": PLAN_PRICE_BASIC, "premium": PLAN_PRICE_PREMIUM}
# Derived, not read directly: billing is "on" iff a secret key is configured.
# Gating/UI built in a later step read this to decide whether to enforce
# entitlements at all (so billing can be built and merged before it's live).
BILLING_ENABLED = bool(STRIPE_SECRET_KEY)
# Presence-only flag (never expose the token itself outside this read) — used
# by app.py's startup guard: a Claude subscription OAuth token is a personal
# entitlement, not a billable API credential, so running it in a deployment
# that also charges paying users is a policy violation worth a loud log.
CLAUDE_CODE_OAUTH_TOKEN_SET = bool(os.environ.get("CLAUDE_CODE_OAUTH_TOKEN"))

# ------------------------------------------------------------------- admin
# Comma-separated emails seeded as admins (is_admin=1) at every boot, once
# each address already has a confirmed account — see container/wiring.py's
# seed_admins(), called from app.py's startup hook. Idempotent (only flips
# rows that aren't already admin) and additive-only: removing an address
# from this list does NOT revoke is_admin from an already-seeded account —
# use the admin panel itself (or a direct db edit) to demote someone.
ADMIN_EMAILS = [e.strip().lower() for e in
               os.environ.get("ADMIN_EMAILS", "").split(",") if e.strip()]
