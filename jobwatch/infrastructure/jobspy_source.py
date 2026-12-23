"""Scrape LinkedIn + Indeed via python-jobspy and normalize results.

Moved out of jobwatch/scrape.py: this module owns the raw JobSpy call, the
enabled-sites config, closed-job filtering, and the normalization that turns
a JobSpy dataframe row into jobwatch's flat posting dict. scrape.py keeps
the pool-first/fresh-scrape-fallback orchestration and imports from here.
"""
import hashlib
import logging
import math
import re

from jobspy import scrape_jobs

from ..container import config
from . import _log_throttle

log = logging.getLogger("jobwatch.scrape")

# Same resilience contract as adzuna_source: failures here are swallowed (one
# source's outage must never block the others), which also means search_
# runner's circuit breaker never sees them. Throttle so a broken scraper
# (site layout change, Cloudflare block) can't log/Sentry-event on every
# search, every profile, every poll cycle.
_LOG_INTERVAL_SECONDS = 300

# Only sites that actually return results are on by default. As of jobspy
# 1.1.82 (2026-07, verified from a residential IP):
#   zip_recruiter — Cloudflare 403s any datacenter IP; never works from a server
#   glassdoor     — upstream broken: location resolver 400s on every input
#   google        — upstream broken: "initial cursor not found" on every query
# Re-enable any of them via JOBSPY_SITES once a jobspy release fixes them.
SITES = config.SITES

_CLOSED_PATTERNS = re.compile(
    r"no longer accepting applications"
    r"|this job is no longer available"
    r"|this position has been filled"
    r"|applications? (?:are )?closed"
    r"|job is closed"
    r"|posting has expired"
    r"|no longer available",
    re.IGNORECASE,
)


def _is_closed(job: dict) -> bool:
    desc = job.get("description") or ""
    title = job.get("title") or ""
    return bool(_CLOSED_PATTERNS.search(desc) or _CLOSED_PATTERNS.search(title))


def _clean(v):
    if v is None:
        return None
    if isinstance(v, float) and math.isnan(v):
        return None
    return v


def _job_id(site: str, row: dict) -> str:
    raw = _clean(row.get("id")) or _clean(row.get("job_url")) or (
        f"{row.get('title')}|{row.get('company')}|{row.get('location')}"
    )
    return f"{site}:{hashlib.sha1(str(raw).encode()).hexdigest()[:16]}"


def _salary_text(row: dict) -> str | None:
    lo, hi = _clean(row.get("min_amount")), _clean(row.get("max_amount"))
    if not lo and not hi:
        return None
    interval = _clean(row.get("interval")) or "yearly"
    cur = _clean(row.get("currency")) or "USD"
    fmt = lambda x: f"{int(x):,}" if x else "?"
    return f"{cur} {fmt(lo)}–{fmt(hi)} {interval}"


def _google_search_term(search: dict) -> str:
    """Google Jobs parses a free-text query, not term+location fields — build
    one from the same search spec so it stays in sync with the other sites."""
    term = search["search_term"]
    location = search.get("location")
    remote = " remote" if search.get("is_remote") else ""
    return f"{term}{remote} jobs" + (f" near {location}" if location else "")


def scrape_uncached(profile_name: str, search: dict) -> list[dict]:
    """Run one JobSpy query across every enabled site; return normalized job dicts."""
    kwargs = {}
    if "google" in SITES:
        kwargs["google_search_term"] = _google_search_term(search)
    try:
        df = scrape_jobs(
            site_name=SITES,
            search_term=search["search_term"],
            # Glassdoor 400s ("location not parsed") on an empty location,
            # which remote-only searches legitimately have — default to a
            # country-wide search instead.
            location=search.get("location") or "United States",
            is_remote=search.get("is_remote", False),
            results_wanted=search.get("results_wanted", 20),
            # Backfill pagination (search_runner): later pages ask JobSpy to
            # start deeper into the same result set so we surface jobs the
            # first page's already-seen postings would otherwise crowd out.
            offset=search.get("offset", 0),
            hours_old=search.get("hours_old", 72),
            linkedin_fetch_description=True,
            description_format="markdown",
            verbose=0,
            **kwargs,
        )
    except Exception:
        if _log_throttle.allow("jobspy", _LOG_INTERVAL_SECONDS):
            log.exception("scrape failed for %s / %r", profile_name, search["search_term"])
        return []

    jobs = []
    skipped = 0
    for _, row in df.iterrows():
        row = row.to_dict()
        site = _clean(row.get("site")) or "unknown"
        desc = _clean(row.get("description")) or ""
        job = {
            "id": _job_id(site, row),
            "profile": profile_name,
            "site": site,
            "title": _clean(row.get("title")) or "Untitled",
            "company": _clean(row.get("company")) or "Unknown",
            "location": _clean(row.get("location")) or "",
            "remote": 1 if _clean(row.get("is_remote")) else 0,
            "url": _clean(row.get("job_url")) or "",
            "salary_text": _salary_text(row),
            "date_posted": str(_clean(row.get("date_posted")) or "") or None,
            "description": desc[:12000],  # cap for scoring-token sanity
        }
        if _is_closed(job):
            skipped += 1
            continue
        jobs.append(job)
    log.info("%s: %r -> %d results (%d closed filtered)", profile_name, search["search_term"], len(jobs), skipped)
    return jobs


class JobSpySource:
    """Adapter implementing domain.gateways.JobSource by delegating to
    scrape_uncached above. Returns the same posting dicts as today (not
    domain.entities.Posting) — scrape.run_search and its callers still work
    with dicts throughout; converting to Posting objects is deferred to the
    use-case step that actually consumes this gateway."""

    #: search_runner's source registry key (config.JOB_SOURCES entries,
    #: pool-cache key component, circuit-breaker poll_state key).
    name = "jobspy"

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
        """search_runner's actual entry point — profile_name is the user's
        search display name (Posting.profile, logging only), threaded down
        from application/poll_user.py, which .search() above has no slot
        for (it only knows term/location/... per domain.gateways.JobSource).
        """
        return scrape_uncached(profile_name, search)
