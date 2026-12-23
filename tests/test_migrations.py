"""Schema migration checks for jobwatch/infrastructure/sqlite/connection.py.

fresh_db (conftest.py) already exercises init() against a brand-new sqlite
file for every other test in the suite; this file additionally asserts the
Phase 0 billing-foundations columns/tables exist and that init() is safe to
run twice (the ALTER-if-missing pattern covers both a fresh install, where
the columns/tables are already in SCHEMA's CREATE TABLE text, and an
upgrade of a pre-Phase-0 db, where the ALTER guards backfill them).
"""
from jobwatch.infrastructure.sqlite import connection as db_connection

NEW_USER_COLUMNS = {
    "is_admin", "stripe_customer_id", "stripe_subscription_id", "plan",
    "trial_ends_at", "current_period_end", "tos_accepted_at",
}


def _tables(c):
    rows = c.execute(
        "SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    return {r["name"] for r in rows}


def test_fresh_init_creates_new_user_columns(fresh_db):
    with db_connection.conn() as c:
        cols = db_connection._table_columns(c, "users")
    assert NEW_USER_COLUMNS <= cols


def test_fresh_init_creates_waitlist_and_stripe_events_tables(fresh_db):
    with db_connection.conn() as c:
        tables = _tables(c)
    assert "waitlist" in tables
    assert "stripe_events" in tables

    with db_connection.conn() as c:
        waitlist_cols = db_connection._table_columns(c, "waitlist")
        stripe_events_cols = db_connection._table_columns(c, "stripe_events")
    assert waitlist_cols == {"email", "created_at", "invited_at", "invite_token_hash"}
    assert stripe_events_cols == {"id", "created_at"}


def test_new_user_columns_have_expected_defaults(fresh_db):
    from jobwatch.infrastructure.sqlite.users import SqliteUserRepo

    users = SqliteUserRepo()
    users.create_user("u-mig", "mig@example.com", "hash", "Mig", "jw-u-mig", "u-mig.tok")
    user = users.get_user("u-mig")
    assert user.is_admin == 0
    assert user.plan == "none"
    assert user.stripe_customer_id is None
    assert user.stripe_subscription_id is None
    assert user.trial_ends_at is None
    assert user.current_period_end is None
    assert user.tos_accepted_at is None


def test_fresh_init_creates_fingerprint_column_and_index(fresh_db):
    with db_connection.conn() as c:
        cols = db_connection._table_columns(c, "jobs")
        indexes = {r["name"] for r in c.execute(
            "SELECT name FROM sqlite_master WHERE type='index' AND tbl_name='jobs'")}
    assert "fingerprint" in cols
    assert "idx_jobs_fp" in indexes


def test_upgrade_from_pre_fingerprint_jobs_table(fresh_db):
    """Simulate a pre-fingerprint-column db (jobs table exists, no
    fingerprint column/index) and confirm init() backfills both without
    erroring — the tricky part being that idx_jobs_fp references a column
    that doesn't exist yet until the ALTER TABLE runs first (see
    connection.py's ordering comment)."""
    with db_connection.conn() as c:
        c.execute("DROP INDEX IF EXISTS idx_jobs_fp")
        c.execute("ALTER TABLE jobs DROP COLUMN fingerprint")
        cols = db_connection._table_columns(c, "jobs")
    assert "fingerprint" not in cols

    db_connection.init()

    with db_connection.conn() as c:
        cols = db_connection._table_columns(c, "jobs")
        indexes = {r["name"] for r in c.execute(
            "SELECT name FROM sqlite_master WHERE type='index' AND tbl_name='jobs'")}
    assert "fingerprint" in cols
    assert "idx_jobs_fp" in indexes


def test_init_is_idempotent(fresh_db):
    """Calling init() again on an already-migrated db must not raise (every
    ALTER is guarded by a column-existence check) and must not disturb
    existing data."""
    from jobwatch.infrastructure.sqlite.users import SqliteUserRepo

    users = SqliteUserRepo()
    users.create_user("u-idem", "idem@example.com", "hash", "Idem",
                      "jw-u-idem", "u-idem.tok")

    db_connection.init()
    db_connection.init()

    user = users.get_user("u-idem")
    assert user is not None
    assert user.email == "idem@example.com"
