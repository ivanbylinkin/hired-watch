"""SearchRunner gateway: multi-source, pool-first job search.

jobwatch/scrape.py used to own this orchestration (pool-first, per-user
is_seen filter, fresh-scrape fallback) for a single JobSpy source while
jobspy_source.py and redis_scrape_cache.py held the raw-scrape and
Redis-pool pieces. This module *is* that orchestration, generalized to any
number of configured JobSource-shaped adapters (container.wiring builds the
registry from config.JOB_SOURCES — Adzuna's official API first when keys
are configured, JobSpy's LinkedIn/Indeed scrape always last as a
best-effort supplement): each source is independently pool-cached and
circuit-breaker-guarded, and results are merged in configured order so an
official source fills a search's result budget before a scrape is even
attempted.

Circuit breaker: infra-to-infra import of infrastructure.sqlite.poll_state
(this module is itself infrastructure) rather than going through the
PollStateRepo Protocol injected into PollUser — that Protocol only exposes
the specific cycle/user-status/health-probe operations poll_user.py needs;
the breaker's "breaker:{source}" keys are search_runner's own concern, not
something application-layer code should know the shape of.
"""
import logging
import threading
import time

from ..container import config
from ..domain.repositories import JobRepo
from . import redis_scrape_cache
from .redis_scrape_cache import RedisScrapeCache
from .sqlite import poll_state as poll_state_kv

log = logging.getLogger("jobwatch.search_runner")

# A breaker-open source is checked (and would otherwise log) on every search
# of every user until its cooldown expires — that's once per user per poll
# cycle, easily hundreds of times for one down source. Rate-limit the log
# line to roughly once per this many seconds per source as a stand-in for
# "once per cycle" without threading an explicit cycle id through here.
_BREAKER_LOG_INTERVAL_SECONDS = 300
_breaker_log_lock = threading.Lock()
_last_breaker_log: dict[str, float] = {}


def _breaker_key(source_name: str) -> str:
    return f"breaker:{source_name}"


def _breaker_is_open(source_name: str) -> bool:
    state = poll_state_kv.get_kv(_breaker_key(source_name)) or {}
    open_until = state.get("open_until")
    if open_until and time.time() < open_until:
        _log_breaker_skip(source_name)
        return True
    return False


def _log_breaker_skip(source_name: str) -> None:
    now = time.time()
    with _breaker_log_lock:
        if now - _last_breaker_log.get(source_name, 0.0) < _BREAKER_LOG_INTERVAL_SECONDS:
            return
        _last_breaker_log[source_name] = now
    log.warning("source %r circuit breaker open; skipping until cooldown expires",
               source_name)


def _breaker_record_failure(source_name: str) -> None:
    key = _breaker_key(source_name)
    state = poll_state_kv.get_kv(key) or {"fails": 0, "open_until": None}
    state["fails"] = int(state.get("fails") or 0) + 1
    if state["fails"] >= config.SCRAPE_BREAKER_THRESHOLD:
        state["open_until"] = time.time() + config.SCRAPE_BREAKER_COOLDOWN_MIN * 60
        log.warning("source %r tripped circuit breaker after %d consecutive "
                   "failures; cooling down %d min", source_name, state["fails"],
                   config.SCRAPE_BREAKER_COOLDOWN_MIN)
    poll_state_kv.set_kv(key, state)


def _breaker_record_success(source_name: str) -> None:
    poll_state_kv.set_kv(_breaker_key(source_name), {"fails": 0, "open_until": None})


class JobBoardSearchRunner:
    """Implements domain.gateways.SearchRunner over one or more JobSource-
    shaped adapters (name, source) pairs, each with a `search_uncached(
    profile_name, search) -> list[dict]` method (see jobspy_source.
    JobSpySource / adzuna_source.AdzunaSource)."""

    def __init__(self, jobs: JobRepo, sources: list[tuple[str, object]] | None = None):
        self._jobs = jobs
        self._cache = RedisScrapeCache()
        self._sem = threading.Semaphore(config.SCRAPE_CONCURRENCY)
        # Ordered [(name, source), ...] — container.wiring builds this from
        # config.JOB_SOURCES; empty by default so a caller that forgets to
        # pass sources gets "no results" rather than an AttributeError.
        self._sources = sources if sources is not None else []

    def run_search(self, profile_name: str, search: dict, user_id: str) -> list[dict]:
        """Return up to results_wanted jobs for this search, new to this
        user, merged across every configured source in order.

        Each source independently draws first from its own shared Redis
        pool for this normalized query, then scrapes/queries for real only
        once that pool has nothing left this user hasn't already seen
        (JobRepo.is_seen) — same pool-first contract as before this was
        multi-source, just repeated per source. A source whose call raises
        never blocks the others (caught here, recorded against its circuit
        breaker, and skipped for the rest of this call)."""
        wanted = search.get("results_wanted", 20)
        jobs: list[dict] = []
        seen_ids: set[str] = set()

        for name, source in self._sources:
            if len(jobs) >= wanted:
                break
            if _breaker_is_open(name):
                continue
            try:
                self._run_one_source(name, source, profile_name, search,
                                     user_id, wanted, jobs, seen_ids)
            except Exception:
                log.exception("%s: source %r failed", profile_name, name)
                _breaker_record_failure(name)
                continue
            _breaker_record_success(name)

        log.info("%s: %r -> %d results (%s)", profile_name, search["search_term"],
                 len(jobs), ",".join(n for n, _ in self._sources) or "no sources configured")
        return jobs

    def _run_one_source(self, name: str, source, profile_name: str, search: dict,
                        user_id: str, wanted: int, jobs: list[dict],
                        seen_ids: set[str]) -> None:
        """Pool-first, then a paginated fresh-scrape backfill for exactly one
        source, mutating `jobs`/`seen_ids` in place. Left to raise on a
        source-call failure — the caller (run_search) is what catches it, for
        the circuit breaker.

        The shared pool (pool_key normalizes on term/location/is_remote only,
        page-agnostic) is drawn once. If that plus prior sources still hasn't
        met `wanted` NEW-to-this-user jobs, scrape fresh and keep paging (via
        the source's offset) until we reach `wanted`, a page yields nothing
        new, a short page signals the board is exhausted, or we hit
        SCRAPE_MAX_PAGES — whichever comes first."""
        if self._cache.enabled:
            pool_key = redis_scrape_cache.pool_key(search, name)
            for job_id in self._cache.candidates(pool_key):
                if len(jobs) >= wanted:
                    return
                if job_id in seen_ids or self._jobs.is_seen(user_id, job_id):
                    continue
                job = self._cache.hydrate(job_id)
                if job is None:
                    continue
                job["profile"] = profile_name
                jobs.append(job)
                seen_ids.add(job_id)

        if len(jobs) >= wanted:
            return

        page_size = max(1, int(search.get("results_wanted", 20)))
        offset = 0
        for _page in range(config.SCRAPE_MAX_PAGES):
            page_search = {**search, "results_wanted": page_size, "offset": offset}
            with self._sem:
                fresh = source.search_uncached(profile_name, page_search)
            if self._cache.enabled:
                # pool_key is page-agnostic, so every page feeds the one
                # shared pool for this query.
                self._cache.add(redis_scrape_cache.pool_key(search, name), fresh)
            new_this_page = 0
            for job in fresh:
                if len(jobs) >= wanted:
                    break
                if job["id"] in seen_ids or self._jobs.is_seen(user_id, job["id"]):
                    continue
                jobs.append(job)
                seen_ids.add(job["id"])
                new_this_page += 1
            # Stop paging when the budget is met, the board ran short (last
            # page), or this page added nothing new — the latter also stops a
            # source that ignores offset (e.g. a single-page API) from being
            # re-fetched SCRAPE_MAX_PAGES times.
            if len(jobs) >= wanted or len(fresh) < page_size or new_this_page == 0:
                return
            offset += len(fresh)
