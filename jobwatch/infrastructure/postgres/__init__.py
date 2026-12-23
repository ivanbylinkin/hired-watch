"""Postgres backend.

This package provides only a *connection* — the dialect-translating psycopg
`conn()` (connection.py) — not a parallel set of repo modules. The existing
repo modules in infrastructure/sqlite/ import their `conn` from
infrastructure/db.py, which dispatches to this backend when USE_LEGACY_DB is
false, so one set of repo SQL serves both backends. The translator maps the
handful of SQLite-isms in that SQL (?/:named placeholders, datetime('now'),
INSERT OR IGNORE, LIKE→ILIKE) to Postgres at execute time.
"""
