"""One-shot, self-verifying SQLite -> Postgres migration.

Run at the cutover (the `db-migrate` compose service, profile "migrate"):

    COMPOSE_PROFILES=migrate docker compose up db-migrate

It reads the live SQLite file **read-only** (config.DB_PATH) and DATABASE_URL,
(re)creates the canonical Postgres schema, truncate-reloads every table, then
**verifies** the copy — per-table row counts + an order-independent primary-key
checksum for every table, plus a full-content checksum for the high-value
tables (users, jobs, tailor_history). It prints a PASS/FAIL line per table and
**exits non-zero** if anything fails, so a bad copy can never be mistaken for a
good one. Re-runnable: it truncates first, so a failed run retries cleanly.

The app keeps serving on SQLite while this runs (read-only on the SQLite side),
and only flips to Postgres when the operator sets USE_LEGACY_DB=false. Nothing
here touches or deletes the SQLite file.
"""
import hashlib
import pathlib
import sqlite3
import sys

import psycopg
from psycopg.rows import dict_row

from jobwatch.container import config

# Load order respects FK references (users before its children). TRUNCATE uses
# CASCADE + RESTART IDENTITY, so order there doesn't matter, but insert order
# does under the FKs.
TABLES = [
    "users", "sessions", "email_tokens", "profiles", "jobs", "usage",
    "tailor_history", "poll_state", "waitlist", "stripe_events", "rate_events",
]
PKS = {
    "users": ("id",),
    "sessions": ("token_hash",),
    "email_tokens": ("token_hash",),
    "profiles": ("user_id",),
    "jobs": ("user_id", "id"),
    "usage": ("user_id", "day", "kind"),
    "tailor_history": ("id",),
    "poll_state": ("key",),
    "waitlist": ("email",),
    "stripe_events": ("id",),
    "rate_events": ("bucket", "key", "day"),
}
# Tables that also get a full-row content checksum (not just count + PK set).
CONTENT_CHECKED = {"users", "jobs", "tailor_history"}

_SCHEMA = (pathlib.Path(__file__).resolve().parents[1]
           / "jobwatch" / "infrastructure" / "postgres" / "schema.sql")


def _open_sqlite() -> sqlite3.Connection:
    # The live DB is WAL-mode, which cannot be opened via ?mode=ro or on a
    # read-only mount — SQLite must touch the -wal/-shm sidecars, so it needs a
    # writable directory. Open a normal handle and enforce read-only at the
    # engine level with PRAGMA query_only: the migration still can never mutate
    # the source of truth, and it correctly sees rows the app has committed but
    # not yet checkpointed out of the WAL (it keeps serving/writing throughout).
    con = sqlite3.connect(config.DB_PATH)
    con.execute("PRAGMA query_only=ON")
    con.row_factory = sqlite3.Row
    return con


def _apply_schema(pg: psycopg.Connection) -> None:
    sql = _SCHEMA.read_text()
    for stmt in (s.strip() for s in sql.split(";")):
        if stmt:
            pg.execute(stmt)
    pg.commit()


def _columns(sq: sqlite3.Connection, table: str) -> list[str]:
    return [r["name"] for r in sq.execute(f"PRAGMA table_info({table})")]


def _copy_table(sq, pg, table: str) -> int:
    cols = _columns(sq, table)
    rows = sq.execute(f"SELECT {', '.join(cols)} FROM {table}").fetchall()
    if rows:
        collist = ", ".join(cols)
        placeholders = ", ".join(["%s"] * len(cols))
        with pg.cursor() as cur:
            cur.executemany(
                f"INSERT INTO {table} ({collist}) VALUES ({placeholders})",
                [tuple(r[c] for c in cols) for r in rows])
    return len(rows)


# Sentinel for NULL so a NULL and the literal string "None" never collide in
# the row rendering below.
_NULL = "\x00"


def _row_str(row) -> str:
    # Stable, type-loose rendering: sorted columns, NULLs marked, values str()'d.
    # Works for both sqlite3.Row and psycopg dict rows via dict().
    d = dict(row)
    return "|".join(f"{k}={_NULL if d[k] is None else d[k]}"
                    for k in sorted(d))


def _checksum(strings: list[str]) -> str:
    # Order-independent: sort the per-row renderings, then hash the whole set.
    h = hashlib.sha256()
    for s in sorted(strings):
        h.update(s.encode("utf-8"))
        h.update(b"\n")
    return h.hexdigest()


def verify(sq, pg, table: str) -> tuple[bool, str]:
    cols = _columns(sq, table)
    sq_rows = sq.execute(f"SELECT {', '.join(cols)} FROM {table}").fetchall()
    with pg.cursor(row_factory=dict_row) as cur:
        pg_rows = cur.execute(
            f"SELECT {', '.join(cols)} FROM {table}").fetchall()

    if len(sq_rows) != len(pg_rows):
        return False, f"count {len(sq_rows)} -> {len(pg_rows)}"

    pk = PKS[table]
    sq_pks = _checksum(["|".join(str(r[c]) for c in pk) for r in sq_rows])
    pg_pks = _checksum(["|".join(str(r[c]) for c in pk) for r in pg_rows])
    if sq_pks != pg_pks:
        return False, "primary-key set differs"

    if table in CONTENT_CHECKED:
        sq_c = _checksum([_row_str(r) for r in sq_rows])
        pg_c = _checksum([_row_str(r) for r in pg_rows])
        if sq_c != pg_c:
            return False, "row content differs"

    return True, f"{len(sq_rows)} rows"


def main() -> int:
    if not config.DATABASE_URL:
        print("DATABASE_URL is unset — nothing to migrate to.", file=sys.stderr)
        return 2
    if not pathlib.Path(config.DB_PATH).exists():
        print(f"SQLite db not found at {config.DB_PATH}", file=sys.stderr)
        return 2

    sq = _open_sqlite()
    pg = psycopg.connect(config.DATABASE_URL, autocommit=False)
    try:
        print(f"source:  {config.DB_PATH}")
        print(f"target:  {config.DATABASE_URL.split('@')[-1]}")
        _apply_schema(pg)

        # Truncate-reload: idempotent, so a failed run retries cleanly. CASCADE
        # clears FK-referenced rows; RESTART IDENTITY resets tailor_history's id.
        pg.execute("TRUNCATE " + ", ".join(TABLES)
                   + " RESTART IDENTITY CASCADE")
        for table in TABLES:
            n = _copy_table(sq, pg, table)
            print(f"  copied {table}: {n}")
        # tailor_history.id was inserted explicitly (GENERATED BY DEFAULT); bump
        # the identity sequence past the max so future app inserts don't collide.
        pg.execute(
            "SELECT setval(pg_get_serial_sequence('tailor_history','id'), "
            "GREATEST((SELECT COALESCE(MAX(id),1) FROM tailor_history), 1))")
        pg.commit()

        print("\nverifying:")
        all_ok = True
        for table in TABLES:
            ok, detail = verify(sq, pg, table)
            print(f"  [{'PASS' if ok else 'FAIL'}] {table}: {detail}")
            all_ok = all_ok and ok

        if not all_ok:
            print("\nMIGRATION VERIFICATION FAILED — do NOT flip "
                  "USE_LEGACY_DB.", file=sys.stderr)
            return 1
        print("\nAll tables verified. Safe to set USE_LEGACY_DB=false.")
        return 0
    finally:
        sq.close()
        pg.close()


if __name__ == "__main__":
    sys.exit(main())
