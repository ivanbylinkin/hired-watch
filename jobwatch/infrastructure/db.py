"""Backend-neutral database facade.

Every repo module imports `conn` from here instead of a concrete backend, so a
single set of repo SQL (infrastructure/sqlite/*.py) serves both backends. The
active backend is chosen per call from config.USE_LEGACY_DB — SQLite when true,
Postgres when false. The decision is read at call time (not import time) so
tests can flip backends by setting config.USE_LEGACY_DB.

NOTE (2026-07): **PROD RUNS POSTGRES** (USE_LEGACY_DB=false) — the cutover is
done. SQLite (the code default) is now the dev/test backend only, NOT legacy-
prod. Despite the package name, infrastructure/sqlite/*.py is the canonical repo
SQL for *both* backends; Postgres reuses it via postgres/connection.py's
translate(). So it is live code, not dead — keep it working. New profiles
columns need a matching entry in postgres/connection.py's _PROFILE_MIGRATIONS
(the prod PG db already exists; init() there never alters existing tables).

app.py calls init() here; the concrete backend creates/verifies its schema.

init() retries on failure: it runs uncaught inside FastAPI's startup hook, so
a transient Postgres blip (a Coolify PG restart, a rolling-deploy connection
overlap, a network hiccup) used to raise PoolTimeout straight out of
startup(), which uvicorn treats as "Application startup failed. Exiting." —
killing the process. `restart: unless-stopped` then respawned it instantly
into the same still-down Postgres, over and over, each cycle logging the same
3-event failure (PoolTimeout / startup-failed / traceback) to Sentry — this is
what burned the free event quota in minutes. Retrying here with backoff lets
a blip that clears within ~2 minutes resolve quietly instead of crash-looping.
"""
import logging
import time

from ..container import config

log = logging.getLogger("jobwatch.db")

_RETRY_DELAYS_S = (1, 2, 4, 8, 16, 30, 30, 30)  # ~2 min total before giving up


def _backend():
    if config.USE_LEGACY_DB:
        from .sqlite import connection
        return connection
    from .postgres import connection
    return connection


def conn():
    """Contextmanager yielding a sqlite3-style connection for the active
    backend (`with conn() as c: c.execute(...)`)."""
    return _backend().conn()


def init():
    backend = _backend()
    for attempt, delay in enumerate((0,) + _RETRY_DELAYS_S, start=1):
        if delay:
            time.sleep(delay)
        try:
            backend.init()
            if attempt > 1:
                log.info("db init succeeded on attempt %d", attempt)
            return
        except Exception:
            if attempt > len(_RETRY_DELAYS_S):
                raise
            log.warning("db init failed (attempt %d/%d), retrying in %ds",
                       attempt, len(_RETRY_DELAYS_S) + 1,
                       _RETRY_DELAYS_S[attempt - 1], exc_info=True)
