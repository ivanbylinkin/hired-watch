"""Redis-backed shared pool of already-scraped postings.

Moved out of jobwatch/scrape.py: this module owns the Redis connection pool,
pool-key derivation, TTL pruning, and the draw/add operations. scrape.py's
run_search calls into this module to pool postings per normalized query
(search_term/location/is_remote — not results_wanted or hours_old) so
overlapping searches across users draw from postings already scraped
instead of re-hitting the job boards. See the redis:// REDIS_URL env var —
unset disables caching entirely (candidates()/hydrate()/add() all no-op or
return empty in that case, same as scrape.py did before this move).
"""
import json
import logging
import time

from ..container import config

log = logging.getLogger("jobwatch.scrape")

REDIS_URL = config.REDIS_URL
SCRAPE_CACHE_TTL_SECONDS = config.SCRAPE_CACHE_TTL_SECONDS

_redis = None
if REDIS_URL:
    import redis
    _redis = redis.Redis.from_url(REDIS_URL, decode_responses=True,
                                  socket_connect_timeout=3, socket_timeout=3)


def pool_key(search: dict, source: str = "jobspy") -> str:
    """Additive change for multi-source search (search_runner.py): `source`
    joins the key so each configured source (adzuna/jobspy/...) pools its
    own results per normalized query instead of colliding on one shared
    pool keyed only by term/location/is_remote. Defaults to "jobspy" so any
    pre-existing cached entries (written before this parameter existed)
    just age out past SCRAPE_CACHE_TTL_SECONDS rather than erroring or
    needing a migration."""
    import hashlib
    parts = [
        (search.get("search_term") or "").strip().lower(),
        (search.get("location") or "").strip().lower(),
        "remote" if search.get("is_remote") else "any",
        source,
    ]
    digest = hashlib.sha1("|".join(parts).encode()).hexdigest()[:20]
    return f"jobwatch:pool:{digest}"


def _job_key(job_id: str) -> str:
    return f"jobwatch:job:{job_id}"


def pool_candidates(pool_key: str) -> list[str]:
    """Prune anything past the TTL, then return remaining ids newest-first."""
    try:
        cutoff = time.time() - SCRAPE_CACHE_TTL_SECONDS
        _redis.zremrangebyscore(pool_key, "-inf", cutoff)
        return _redis.zrevrange(pool_key, 0, -1)
    except Exception:
        log.warning("redis unavailable reading scrape pool, scraping fresh", exc_info=True)
        return []


def hydrate(job_id: str) -> dict | None:
    try:
        raw = _redis.get(_job_key(job_id))
    except Exception:
        return None
    return json.loads(raw) if raw else None


def pool_add(pool_key: str, jobs: list[dict]):
    if not jobs:
        return
    try:
        now = time.time()
        pipe = _redis.pipeline()
        for job in jobs:
            pipe.set(_job_key(job["id"]), json.dumps(job), ex=SCRAPE_CACHE_TTL_SECONDS)
            pipe.zadd(pool_key, {job["id"]: now})
        pipe.execute()
    except Exception:
        log.warning("redis unavailable writing scrape pool", exc_info=True)


class RedisScrapeCache:
    """Adapter implementing domain.gateways.ScrapeCache by delegating to the
    module-level functions above."""

    @property
    def enabled(self) -> bool:
        """False when REDIS_URL is unset — callers (search_runner.py) skip
        the pool entirely and always scrape fresh, same as scrape.py did."""
        return _redis is not None

    def candidates(self, pool_key: str) -> list[str]:
        return pool_candidates(pool_key)

    def hydrate(self, job_id: str) -> dict | None:
        return hydrate(job_id)

    def add(self, pool_key: str, postings: list[dict]) -> None:
        pool_add(pool_key, postings)
