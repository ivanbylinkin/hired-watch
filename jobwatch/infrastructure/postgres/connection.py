"""Postgres connection + a dialect translator that lets the SQLite repo SQL
run unmodified against Postgres.

The repos (infrastructure/sqlite/*.py) speak the SQLite dialect: `?`/`:named`
placeholders, `datetime('now')`, `INSERT OR IGNORE`, case-insensitive `LIKE`.
`translate()` rewrites each statement to the psycopg/Postgres equivalent at
execute time, so there is exactly one copy of the repo SQL and no dialect
drift. `_ConnShim` mimics the tiny slice of the sqlite3 API the repos use:
`conn.execute(sql, params) -> cursor` with `.fetchone()/.fetchall()/.rowcount`
and dict-style rows.

Transaction semantics match sqlite/connection.py's conn(): every statement in
one `with conn()` block runs in a single transaction that commits on clean exit
and rolls back on exception (psycopg's connection context does exactly this).
"""
import re
import threading
from contextlib import contextmanager

from ...container import config

# to_char() renders the same 'YYYY-MM-DD HH:MM:SS' UTC text SQLite's
# datetime('now') produces, and 'YYYY-MM-DD' for date('now') — keeping the
# TEXT-timestamp representation identical across backends.
_NOW = "(now() AT TIME ZONE 'utc')"
_DT = f"to_char({_NOW}, 'YYYY-MM-DD HH24:MI:SS')"
_DATE = f"to_char({_NOW}, 'YYYY-MM-DD')"
_MONTH = f"to_char({_NOW}, 'YYYY-MM')"

# datetime('now', ?) — SQLite date math, e.g. param '-14 days'. The modifier
# is already a valid Postgres interval literal, so bind it as an interval.
_DT_MOD_RE = re.compile(r"datetime\(\s*'now'\s*,\s*\?\s*\)")
_MONTH_RE = re.compile(r"strftime\(\s*'%Y-%m'\s*,\s*'now'\s*\)")
_NAMED_RE = re.compile(r":(\w+)")
_LIKE_RE = re.compile(r"\bLIKE\b")


def translate(sql: str) -> str:
    """Rewrite one SQLite-dialect statement to Postgres. Order matters:
    named params are converted before datetime() expressions introduce their
    own colons (HH24:MI:SS), and multi-arg datetime() before the bare form."""
    conflict = ""
    if "INSERT OR IGNORE" in sql:
        # SQLite's ignore-on-any-conflict → Postgres ON CONFLICT DO NOTHING
        # (no target = any unique/pk violation). rowcount is 1 on insert, 0 on
        # skip in both, so callers reading rowcount are unaffected.
        sql = sql.replace("INSERT OR IGNORE", "INSERT")
        conflict = " ON CONFLICT DO NOTHING"
    # :named -> %(named)s  (do this first, before to_char adds ':' in quotes)
    sql = _NAMED_RE.sub(r"%(\1)s", sql)
    # datetime('now', ?) -> now()+interval, keeping the '?' for the generic pass
    sql = _DT_MOD_RE.sub(
        f"to_char({_NOW} + (?)::interval, 'YYYY-MM-DD HH24:MI:SS')", sql)
    sql = sql.replace("datetime('now')", _DT)
    sql = sql.replace("date('now')", _DATE)
    # strftime('%Y-%m','now') -> to_char(now, 'YYYY-MM') — the monthly usage
    # counter's period key (infrastructure/sqlite/usage.py bump_usage_monthly).
    sql = _MONTH_RE.sub(_MONTH, sql)
    # SQLite LIKE is case-insensitive for ASCII; ILIKE preserves that.
    sql = _LIKE_RE.sub("ILIKE", sql)
    # positional ? -> %s (no literal '%' or '?' appears in the repo SQL text,
    # so a plain replace is safe)
    sql = sql.replace("?", "%s")
    return sql + conflict


class _ConnShim:
    """Adapts a psycopg connection to the sqlite3-style API the repos use."""

    def __init__(self, pgconn):
        self._c = pgconn

    def execute(self, sql, params=None):
        # params is None for no-argument statements — psycopg then skips
        # parameter parsing entirely, so any literal '%' (e.g. LIKE 'status:%')
        # stays literal. Statements that carry params never contain a literal
        # '%', so translated %s/%(name)s placeholders bind cleanly.
        return self._c.execute(translate(sql), params)


_pool = None
_pool_lock = threading.Lock()


def _get_pool():
    global _pool
    if _pool is None:
        with _pool_lock:
            if _pool is None:
                if not config.DATABASE_URL:
                    raise RuntimeError(
                        "DATABASE_URL is unset but the Postgres backend is "
                        "active (USE_LEGACY_DB=false)")
                # Imported lazily so the default (SQLite) deploy never needs
                # psycopg installed/importable.
                from psycopg.rows import dict_row
                from psycopg_pool import ConnectionPool
                _pool = ConnectionPool(
                    conninfo=config.DATABASE_URL,
                    kwargs={"row_factory": dict_row, "autocommit": False},
                    min_size=config.PG_POOL_MIN_SIZE,
                    max_size=config.PG_POOL_MAX_SIZE, open=True)
    return _pool


@contextmanager
def conn():
    with _get_pool().connection() as pgconn:
        # psycopg commits on clean block exit, rolls back on exception —
        # same contract as sqlite/connection.py's conn().
        yield _ConnShim(pgconn)


# Columns added after prod's Postgres db was first created (cutover ran
# 2026-07-10). schema.sql (CREATE-IF-NOT-EXISTS) never alters an existing
# table, so a column added later needs an explicit ADD here — the Postgres
# analogue of the "ALTER TABLE ... ADD COLUMN" blocks in sqlite/connection.py.
# Each is `IF NOT EXISTS`, so this is idempotent and a no-op on fresh dbs that
# already got the column from schema.sql. Append (never edit/remove) entries.
_PROFILE_MIGRATIONS = (
    # skip-only polling control (domain/poll_skip.py); replaced the old boolean
    # poll_paused, which stays a dead column for the sqlite->pg copy.
    "ALTER TABLE profiles ADD COLUMN IF NOT EXISTS poll_skip_until TEXT",
    # three-tier plans: which paid product a subscription is for (free/basic/
    # premium). See domain/entitlements.py.
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS tier TEXT DEFAULT 'free'",
    # two-key split: a second scoped OpenRouter key for the expensive extras
    # workload, so it can't starve evaluations. See infrastructure/openrouter/
    # credit.py.
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS openrouter_premium_key TEXT",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS openrouter_premium_key_hash TEXT",
    # free-text personal background feeding cover-letter voice — see
    # infrastructure/cover_letters.py.
    "ALTER TABLE profiles ADD COLUMN IF NOT EXISTS cover_context TEXT NOT NULL DEFAULT ''",
    # scheduled tier switch (deferred downgrade/cancel), so the Billing tab can
    # show a pending plan change before it lands. See application/change_plan.py.
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS pending_tier TEXT",
    # once-per-account free-trial guard: 1 after any trialing subscription has
    # been observed, so a re-subscribe checkout is created without a second
    # trial. See application/start_checkout.py + handle_stripe_event.py.
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS trial_used INTEGER DEFAULT 0",
    # admin per-user override of the monthly evaluate cap (limits["score_month"]).
    # NULL = use the tier default. See application/set_score_limit.py +
    # get_entitlement.py's _resolve.
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS score_month_override INTEGER",
)


def init():
    """Apply the canonical schema, then any post-cutover column migrations
    (both idempotent). scripts/migrate_to_postgres.py applies the schema and
    loads data; on a normal boot this is a CREATE-IF-NOT-EXISTS no-op plus the
    ADD-COLUMN-IF-NOT-EXISTS migrations below."""
    import pathlib
    schema = (pathlib.Path(__file__).parent / "schema.sql").read_text()
    # psycopg's extended protocol runs one command per execute; split the
    # script on ';' (no statement here contains an embedded ';'). schema.sql is
    # already valid Postgres — execute it raw (NOT through translate(), whose
    # named-param pass would mangle the HH24:MI:SS colons in the DEFAULTs).
    statements = [s.strip() for s in schema.split(";") if s.strip()]
    with _get_pool().connection() as pgconn:
        for stmt in statements:
            pgconn.execute(stmt)
        for stmt in _PROFILE_MIGRATIONS:
            pgconn.execute(stmt)
