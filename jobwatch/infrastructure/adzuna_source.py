"""Adzuna job-search API adapter — the official-API primary source
(infrastructure/search_runner.py demotes JobSpy's LinkedIn/Indeed scrape to
a best-effort supplement behind this one; see container.wiring's source
registry, built from config.JOB_SOURCES).

Normalizes Adzuna's response into the exact same posting-dict shape
jobspy_source.scrape_uncached produces (same keys, same "{site}:{id}" id
scheme, same 12000-char description cap) so search_runner and
application/poll_user.py can treat every configured source identically.

US-only for now: the API path hardcodes the "/us/" country segment. A
later step could map search.location to a country code for international
support; every deployment today searches "United States" regardless of a
user's location text (same limitation the `where` param already has —
Adzuna's location resolver is US-focused when the country path is /us/).
"""
import html
import logging
import math
import re

import requests

from ..container import config
from . import _log_throttle

log = logging.getLogger("jobwatch.adzuna_source")

# This source swallows its own failures (see scrape_uncached's docstring) so
# search_runner's circuit breaker never sees them and never opens — without
# a throttle, a single revoked key / outage logs (and Sentry-events) on
# every search, every profile, every poll cycle. One line per cooldown.
_LOG_INTERVAL_SECONDS = 300

ADZUNA_SEARCH_URL = "https://api.adzuna.com/v1/api/jobs/us/search/1"
# Adzuna's own per-request cap; asking for more just gets clamped server-side.
_MAX_RESULTS_PER_PAGE = 50

_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


def _clean_description(text: str) -> str:
    text = html.unescape(text or "")
    text = _TAG_RE.sub(" ", text)
    text = _WS_RE.sub(" ", text).strip()
    return text[:12000]  # cap for scoring-token sanity, same as jobspy_source


def _salary_text(item: dict) -> str | None:
    lo, hi = item.get("salary_min"), item.get("salary_max")
    if not lo and not hi:
        return None
    fmt = lambda x: f"{int(x):,}" if x else "?"
    if lo and hi and round(lo) != round(hi):
        return f"USD {fmt(lo)}–{fmt(hi)} yearly"
    return f"USD {fmt(lo or hi)} yearly"


def _date_posted(item: dict) -> str | None:
    """Adzuna's "created" is a full ISO timestamp ("2026-06-30T12:34:56Z");
    jobspy_source stores just a date — trim to match."""
    created = item.get("created")
    return created.split("T", 1)[0] if created else None


def _job_id(item: dict) -> str | None:
    adzuna_id = item.get("id")
    return f"adzuna:{adzuna_id}" if adzuna_id else None


def scrape_uncached(profile_name: str, search: dict) -> list[dict]:
    """Query Adzuna for one search spec; return normalized job dicts.

    Same resilience contract as jobspy_source.scrape_uncached: any failure
    (missing keys, network error, timeout, non-2xx, bad JSON) is logged and
    swallowed — this always returns a list, never raises, so one source's
    outage never blocks a user's other configured source (search_runner
    still wraps this in its own try/except for the circuit breaker, but the
    normal-operation contract here is "never raise for an ordinary API
    hiccup").
    """
    if not (config.ADZUNA_APP_ID and config.ADZUNA_APP_KEY):
        # No keys configured — config.JOB_SOURCES's default already omits
        # "adzuna" in that case, and wiring.py skips building this source at
        # all, so reaching here means JOB_SOURCES was set explicitly without
        # keys. Fail quiet rather than spamming logs every poll.
        return []

    term = search["search_term"]
    if search.get("is_remote"):
        # Adzuna has no structured remote flag; folding "remote" into the
        # free-text query is the closest approximation the API offers.
        term = f"{term} remote"
    hours_old = search.get("hours_old", 72)
    max_days_old = max(1, math.ceil(hours_old / 24))
    params = {
        "app_id": config.ADZUNA_APP_ID,
        "app_key": config.ADZUNA_APP_KEY,
        "what": term,
        "where": search.get("location") or "United States",
        "max_days_old": max_days_old,
        "results_per_page": min(search.get("results_wanted", 20), _MAX_RESULTS_PER_PAGE),
        "content-type": "application/json",
    }
    try:
        resp = requests.get(ADZUNA_SEARCH_URL, params=params, timeout=10)
        resp.raise_for_status()
        data = resp.json()
    except Exception:
        if _log_throttle.allow("adzuna", _LOG_INTERVAL_SECONDS):
            log.exception("adzuna search failed for %s / %r", profile_name, search["search_term"])
        return []

    jobs = []
    for item in data.get("results") or []:
        job_id = _job_id(item)
        if job_id is None:
            continue
        jobs.append({
            "id": job_id,
            "profile": profile_name,
            "site": "adzuna",
            "title": item.get("title") or "Untitled",
            "company": (item.get("company") or {}).get("display_name") or "Unknown",
            "location": (item.get("location") or {}).get("display_name") or "",
            # Adzuna doesn't return a per-listing remote flag — mirror the
            # request's own is_remote (folded into `what` above) rather than
            # trying to infer it from free text.
            "remote": 1 if search.get("is_remote") else 0,
            "url": item.get("redirect_url") or "",
            "salary_text": _salary_text(item),
            "date_posted": _date_posted(item),
            "description": _clean_description(item.get("description")),
        })
    log.info("%s: %r -> %d results (adzuna)", profile_name, search["search_term"], len(jobs))
    return jobs


class AdzunaSource:
    """Adapter implementing domain.gateways.JobSource by delegating to
    scrape_uncached above (same pattern as jobspy_source.JobSpySource)."""

    #: search_runner's source registry key (config.JOB_SOURCES entries,
    #: pool-cache key component, circuit-breaker poll_state key).
    name = "adzuna"

    def search(self, term: str, location: str, is_remote: bool, hours_old: int,
              results_wanted: int) -> list[dict]:
        search = {
            "search_term": term,
            "location": location,
            "is_remote": is_remote,
            "hours_old": hours_old,
            "results_wanted": results_wanted,
        }
        return scrape_uncached(term, search)

    def search_uncached(self, profile_name: str, search: dict) -> list[dict]:
        """search_runner's actual entry point — see JobSpySource's twin
        method for why profile_name is threaded separately from .search()."""
        return scrape_uncached(profile_name, search)
