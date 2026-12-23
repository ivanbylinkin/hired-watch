"""Phase G ops hardening: WAL journal mode on every connection, and the
GET /health db write-probe (200 healthy / 503 degraded)."""
import json

from jobwatch.infrastructure.sqlite import connection as db_connection
from jobwatch.infrastructure.sqlite import poll_state


# ------------------------------------------------------------------ WAL

def test_conn_sets_wal_and_busy_timeout(tmp_path, monkeypatch):
    """conn() must put the db in WAL journal mode (readers don't block the
    writer) and set a 5s busy_timeout, on every connection — checked across two
    consecutive connections on a fresh tmp db."""
    monkeypatch.setattr(db_connection, "DB_PATH", str(tmp_path / "wal.db"))
    db_connection.init()
    for _ in range(2):  # per-connection, not just the first one
        with db_connection.conn() as c:
            assert c.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
            assert c.execute("PRAGMA busy_timeout").fetchone()[0] == 5000


def test_wal_persists_in_db_file(tmp_path, monkeypatch):
    """journal_mode=WAL is a database-file property once set: a raw
    sqlite3.connect (no pragmas) on a file initialised through conn()
    already reports wal."""
    import sqlite3
    path = tmp_path / "wal2.db"
    monkeypatch.setattr(db_connection, "DB_PATH", str(path))
    db_connection.init()
    raw = sqlite3.connect(path)
    try:
        assert raw.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    finally:
        raw.close()


# -------------------------------------------------------------- /health

def test_health_ok_writes_probe(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}
    # the probe really wrote to poll_state
    with db_connection.conn() as c:
        row = c.execute(
            "SELECT value FROM poll_state WHERE key='health_probe'").fetchone()
    assert row is not None
    assert "at" in json.loads(row["value"])


def test_health_degraded_on_db_failure(client, monkeypatch):
    """Probe failure (any exception) → 503 {"status": "degraded"}. The wired
    SqlitePollStateRepo.write_health_probe delegates to the module-level
    function, so patching that intercepts the wired singleton too."""
    def boom():
        raise RuntimeError("disk on fire")

    monkeypatch.setattr(poll_state, "write_health_probe", boom)
    resp = client.get("/health")
    assert resp.status_code == 503
    assert resp.json() == {"status": "degraded"}


# -------------------------------------------------------------- /livez

def test_livez_ok_even_when_db_down(client, monkeypatch):
    """/livez is the container HEALTHCHECK target: process-up only, NO db. It
    must stay 200 even when the db write-probe would fail — otherwise a busy
    worker or a cold/contended Postgres marks the container unhealthy and gets
    it dropped from Traefik, 504-ing the whole app (the bug this split fixes).
    Contrast with /health above, which correctly 503s on the same failure."""
    def boom():
        raise RuntimeError("db on fire")

    monkeypatch.setattr(poll_state, "write_health_probe", boom)
    resp = client.get("/livez")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}
