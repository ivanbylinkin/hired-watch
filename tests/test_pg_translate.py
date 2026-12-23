"""Unit tests for the SQLite->Postgres dialect translator (no DB needed).

This is the highest-risk surface of the Postgres backend — a single regex
mistake would silently corrupt queries — so it is covered directly and always
runs, independent of whether a Postgres server is available.
"""
from jobwatch.infrastructure.postgres.connection import translate


def test_positional_placeholders():
    assert translate("SELECT * FROM t WHERE a=? AND b=?") == \
        "SELECT * FROM t WHERE a=%s AND b=%s"


def test_named_placeholders():
    assert translate("INSERT INTO t (a,b) VALUES (:a, :b)") == \
        "INSERT INTO t (a,b) VALUES (%(a)s, %(b)s)"


def test_insert_or_ignore_appends_on_conflict():
    out = translate("INSERT OR IGNORE INTO t (a) VALUES (?)")
    assert out == "INSERT INTO t (a) VALUES (%s) ON CONFLICT DO NOTHING"


def test_datetime_now():
    out = translate("UPDATE t SET x=datetime('now') WHERE id=?")
    assert "to_char((now() AT TIME ZONE 'utc'), 'YYYY-MM-DD HH24:MI:SS')" in out
    assert out.endswith("WHERE id=%s")
    assert "datetime(" not in out


def test_date_now():
    out = translate("VALUES (?, date('now'), ?, 0)")
    assert "to_char((now() AT TIME ZONE 'utc'), 'YYYY-MM-DD')" in out
    assert "date('now')" not in out


def test_datetime_now_with_modifier_becomes_interval():
    out = translate("WHERE first_seen >= datetime('now', ?) LIMIT 1")
    # the modifier '?' survives as a positional placeholder bound as an interval
    assert "(%s)::interval" in out
    assert "datetime(" not in out


def test_like_becomes_ilike():
    out = translate("WHERE title LIKE ? ESCAPE '\\'")
    assert "ILIKE %s ESCAPE" in out
    assert "LIKE" not in out.replace("ILIKE", "")


def test_literal_percent_in_no_param_query_is_untouched():
    # poll_state's LIKE 'status:%' — the '%' must stay literal (the shim passes
    # params=None for these, so psycopg never interprets it).
    out = translate("SELECT key FROM poll_state WHERE key LIKE 'status:%'")
    assert "'status:%'" in out
    assert "ILIKE" in out


def test_colons_inside_datetime_format_not_treated_as_named_params():
    # regression: the HH24:MI:SS colons introduced by the datetime rewrite must
    # not be re-parsed into %(MI)s / %(SS)s. Named-param pass runs first.
    out = translate("SELECT datetime('now')")
    assert "%(MI)s" not in out and "%(SS)s" not in out
    assert "HH24:MI:SS" in out
