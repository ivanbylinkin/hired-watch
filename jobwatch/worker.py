"""Scheduler-only entrypoint (the poll/digest worker container).

Run as `python -m jobwatch.worker`. This is the second half of the
web/worker split: the web container serves HTTP with the in-process scheduler
disabled (JOBWATCH_DISABLE_SCHEDULER=1), and exactly one of these runs the
APScheduler poll cycle + daily digest. Splitting the heavy poll work
(scrape → LLM score → PDF render) out of the request-serving process is what
stops a poll spike from starving web serving (the 504 cause).

Only meaningful once the DB is Postgres — two containers must not share one
SQLite file. It does NOT create/verify schema (the web container's startup and
the migration container own that); it just waits for the DB to be reachable,
then starts the scheduler and blocks forever.
"""
import logging
import threading
import time

from .container import config
from .infrastructure import apscheduler_runner, db
from .presentation.http._poll_guard import _guarded_digest, _guarded_poll

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(name)s %(levelname)s %(message)s")
log = logging.getLogger("jobwatch.worker")


def _wait_for_db(attempts: int = 60, delay: float = 2.0) -> None:
    for i in range(attempts):
        try:
            with db.conn() as c:
                c.execute("SELECT 1")
            return
        except Exception as e:  # noqa: BLE001 — retry any connection failure
            log.info("db not ready (attempt %d/%d): %s", i + 1, attempts, e)
            time.sleep(delay)
    raise RuntimeError("database never became reachable")


def main() -> None:
    # The worker's entire job IS the scheduler. JOBWATCH_DISABLE_SCHEDULER=1 is
    # meant for the web container, but Coolify injects env vars into every
    # compose service and can't scope them per-container, so the flag leaks in
    # here. Force it off in-process (both this module and apscheduler_runner
    # read config.DISABLE_SCHEDULER live at call time) so a leaked flag can
    # never silently turn the sole poller into a no-op.
    if config.DISABLE_SCHEDULER:
        log.info(
            "JOBWATCH_DISABLE_SCHEDULER leaked into the worker — overriding; "
            "the worker always runs the scheduler")
        config.DISABLE_SCHEDULER = False
    _wait_for_db()
    log.info("db reachable — starting scheduler")
    apscheduler_runner.start(_guarded_poll, _guarded_digest)
    # BackgroundScheduler runs its jobs on daemon threads; block the main
    # thread so the process stays alive.
    threading.Event().wait()


if __name__ == "__main__":
    main()
