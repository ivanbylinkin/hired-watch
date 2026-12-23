"""SQLite connection, schema, and migrations.

This module owns the live DB_PATH — jobwatch.db.DB_PATH is kept only as a
read-time alias for backward compatibility (see db.py); code that needs to
repoint the database (tests) must monkeypatch *this* module's DB_PATH, since
conn() reads it here at call time.
"""
import os
import sqlite3
import threading
from contextlib import contextmanager

from ...container import config

DB_PATH = config.DB_PATH
_lock = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id                 TEXT PRIMARY KEY,          -- secrets.token_hex(8)
    email              TEXT NOT NULL UNIQUE,      -- stored lowercased
    password_hash      TEXT NOT NULL,             -- argon2id
    display_name       TEXT NOT NULL DEFAULT '',
    created_at         TEXT DEFAULT (datetime('now')),
    email_confirmed_at TEXT,                      -- NULL = unconfirmed
    ntfy_topic         TEXT NOT NULL,             -- "jw-{id}-{random}"
    action_token       TEXT NOT NULL,             -- "{id}.{secret}"; rides in ntfy button URLs
    is_active          INTEGER DEFAULT 1,
    openrouter_key     TEXT,                      -- per-user capped OpenRouter EVAL key (see credit.py)
    openrouter_key_hash TEXT,                      -- its OpenRouter-side identifier
    openrouter_premium_key TEXT,                   -- per-user capped OpenRouter EXTRAS key (tailor/cover/assist)
    openrouter_premium_key_hash TEXT,              -- its OpenRouter-side identifier
    is_admin           INTEGER DEFAULT 0,
    stripe_customer_id TEXT,
    stripe_subscription_id TEXT,
    plan               TEXT DEFAULT 'none',        -- none|trialing|active|past_due|canceled|comped
    tier               TEXT DEFAULT 'free',        -- free|basic|premium — which paid product the sub is for
    trial_ends_at      TEXT,
    current_period_end TEXT,
    pending_tier       TEXT,                       -- scheduled tier switch (deferred downgrade/cancel); NULL = none
    tos_accepted_at    TEXT,
    trial_used         INTEGER DEFAULT 0,           -- 1 once a free trial has ever been consumed (blocks a second trial)
    score_month_override INTEGER                    -- admin per-user monthly evaluate cap; NULL = tier default
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,                  -- sha256(raw cookie value)
    user_id    TEXT NOT NULL REFERENCES users(id),
    created_at TEXT DEFAULT (datetime('now')),
    expires_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS email_tokens (
    token_hash TEXT PRIMARY KEY,                  -- sha256(raw emailed token)
    user_id    TEXT NOT NULL REFERENCES users(id),
    purpose    TEXT NOT NULL,                     -- 'confirm' | 'reset'
    created_at TEXT DEFAULT (datetime('now')),
    expires_at TEXT NOT NULL,
    used_at    TEXT
);
CREATE TABLE IF NOT EXISTS profiles (             -- one per user
    user_id          TEXT PRIMARY KEY REFERENCES users(id),
    notify_threshold INTEGER DEFAULT 70,
    criteria         TEXT NOT NULL DEFAULT '',
    effort_prompt    TEXT NOT NULL DEFAULT '',
    tailor_resume    INTEGER DEFAULT 1,
    cover_letter     INTEGER DEFAULT 0,      -- opt-in cover-letter generation
    score_with_resume INTEGER DEFAULT 0,     -- feed resume into scoring prompt
    max_resume_pages INTEGER DEFAULT 1,      -- tailored-resume page-length cap
    resume_md        TEXT NOT NULL DEFAULT '',
    cover_context    TEXT NOT NULL DEFAULT '',  -- free-text personal background feeding cover-letter voice
    searches_json    TEXT NOT NULL DEFAULT '[]',
    active           INTEGER DEFAULT 1,
    poll_skip_until  TEXT,                     -- naive-local ISO; polling resumes at this time (NULL = not skipping)
    ntfy_verified_at TEXT,                     -- last successful ntfy test; NULL = never
    email_digest     INTEGER,                  -- daily digest: NULL=auto, 1=on, 0=off

    updated_at       TEXT DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS jobs (
    user_id       TEXT NOT NULL,
    id            TEXT NOT NULL,         -- "{site}:{site_job_id_or_url_hash}"
    site          TEXT,
    title         TEXT,
    company       TEXT,
    location      TEXT,
    remote        INTEGER,
    url           TEXT,
    salary_text   TEXT,
    description   TEXT,
    first_seen    TEXT DEFAULT (datetime('now')),
    score         INTEGER,               -- 0-100, NULL=unscored, -1=failed
    rationale     TEXT,
    notified      INTEGER DEFAULT 0,
    tailor_status TEXT DEFAULT NULL,     -- NULL | requested | done | failed
    tailor_file   TEXT DEFAULT NULL,
    tailor_docx_file TEXT DEFAULT NULL,
    cover_status  TEXT DEFAULT NULL,     -- NULL | requested | done | failed
    cover_file    TEXT DEFAULT NULL,
    cover_docx_file TEXT DEFAULT NULL,
    effort        TEXT DEFAULT NULL,
    date_posted   TEXT DEFAULT NULL,
    fingerprint   TEXT DEFAULT NULL,    -- sha1(company|title|city), cross-source dedupe
    PRIMARY KEY (user_id, id)
);
CREATE INDEX IF NOT EXISTS idx_jobs_user ON jobs(user_id);
CREATE TABLE IF NOT EXISTS usage (              -- per-user daily quota counters
    user_id TEXT NOT NULL,
    day     TEXT NOT NULL,                      -- UTC date
    kind    TEXT NOT NULL,                      -- 'tailor' | 'upload' | 'score'
    count   INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, day, kind)
);
CREATE TABLE IF NOT EXISTS tailor_history (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id       TEXT NOT NULL,
    job_id        TEXT NOT NULL,
    filename      TEXT NOT NULL,
    docx_filename TEXT DEFAULT NULL,
    kind          TEXT NOT NULL DEFAULT 'resume',   -- 'resume' | 'cover'
    created_at    TEXT DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_tailor_history_job ON tailor_history(job_id);
CREATE TABLE IF NOT EXISTS cost_history (       -- per-user monthly LLM cost
    user_id     TEXT NOT NULL,                  -- snapshots. OpenRouter's key
    month       TEXT NOT NULL,                  -- usage resets monthly, so we
    cost        REAL NOT NULL DEFAULT 0,        -- snapshot each month's spend
    recorded_at TEXT DEFAULT (datetime('now')), -- to keep a lifetime total.
    PRIMARY KEY (user_id, month)                -- See application/list_users_admin.py.
);
CREATE TABLE IF NOT EXISTS poll_state (        -- cycle/per-user poll progress,
    key   TEXT PRIMARY KEY,                    -- survives restarts so an
    value TEXT NOT NULL                        -- interrupted cycle can resume
);
CREATE TABLE IF NOT EXISTS waitlist (           -- public-beta waitlist signups
    email             TEXT PRIMARY KEY,
    created_at        TEXT DEFAULT (datetime('now')),
    invited_at        TEXT,                     -- NULL = not yet invited
    invite_token_hash TEXT                       -- sha256 of the one-time invite token
);
CREATE TABLE IF NOT EXISTS feedback (            -- site-wide feedback widget submissions
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    TEXT DEFAULT NULL,                -- NULL = anonymous submitter
    email      TEXT DEFAULT NULL,                -- optional contact
    message    TEXT NOT NULL,
    page_path  TEXT DEFAULT NULL,                -- page the widget was opened from
    created_at TEXT DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS stripe_events (       -- webhook idempotency ledger
    id         TEXT PRIMARY KEY,                -- Stripe event id
    created_at TEXT DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS rate_events (         -- durable daily rate-limit counters
    bucket TEXT NOT NULL,                        -- 'signup_ip' | 'email_addr'
    key    TEXT NOT NULL,                        -- client IP or target email address
    day    TEXT NOT NULL,                        -- UTC date, 'YYYY-MM-DD'
    count  INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (bucket, key, day)
);
"""


@contextmanager
def conn():
    with _lock:
        c = sqlite3.connect(DB_PATH)
        c.row_factory = sqlite3.Row
        # WAL: readers don't block the writer and vice versa (and it lets a
        # second process — e.g. a poll worker — read while the app writes).
        # journal_mode is a database-level setting that persists in
        # the file once set, but sqlite3 still requires the pragma on every
        # new connection to report/confirm it; busy_timeout is genuinely
        # per-connection (not persisted) so it must be set here every time
        # regardless. Harmless to repeat both on every conn() call. The
        # global _lock above already serializes writers within this process,
        # so busy_timeout mainly guards against an external process (e.g. a
        # `sqlite3` shell open on the file) holding a lock briefly.
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA busy_timeout=5000")
        try:
            yield c
            c.commit()
        finally:
            c.close()


def _table_columns(c: sqlite3.Connection, table: str) -> set[str]:
    try:
        return {r["name"] for r in c.execute(f"PRAGMA table_info({table})")}
    except sqlite3.OperationalError:
        return set()


def init():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    with conn() as c:
        # Fresh-start migration: the pre-multi-user jobs table had no user_id.
        # Keep it as jobs_legacy (never read) and let the new schema create jobs.
        cols = _table_columns(c, "jobs")
        if cols and "user_id" not in cols:
            c.execute("ALTER TABLE jobs RENAME TO jobs_legacy")
        cols = _table_columns(c, "tailor_history")
        if cols and "user_id" not in cols:
            c.execute("ALTER TABLE tailor_history RENAME TO tailor_history_legacy")
        c.executescript(SCHEMA)
        # columns added after the table first shipped
        profile_cols = _table_columns(c, "profiles")
        if "score_with_resume" not in profile_cols:
            c.execute("ALTER TABLE profiles "
                      "ADD COLUMN score_with_resume INTEGER DEFAULT 0")
        if "max_resume_pages" not in profile_cols:
            c.execute("ALTER TABLE profiles "
                      "ADD COLUMN max_resume_pages INTEGER DEFAULT 1")
        if "cover_letter" not in profile_cols:
            c.execute("ALTER TABLE profiles "
                      "ADD COLUMN cover_letter INTEGER DEFAULT 0")
        if "cover_context" not in profile_cols:
            c.execute("ALTER TABLE profiles "
                      "ADD COLUMN cover_context TEXT NOT NULL DEFAULT ''")
        if "poll_skip_until" not in profile_cols:
            # naive-local ISO of when scheduled polling resumes for this user;
            # NULL = not skipping. Replaces the old boolean poll_paused (which
            # stays as a dead column on DBs that already had it). See
            # domain/poll_skip.py.
            c.execute("ALTER TABLE profiles ADD COLUMN poll_skip_until TEXT")
        if "scrape_cursor" not in profile_cols:
            c.execute("ALTER TABLE profiles "
                      "ADD COLUMN scrape_cursor INTEGER DEFAULT 0")
        if "last_poll_at" not in profile_cols:
            # ISO-8601 UTC of this user's last completed poll; NULL = never
            # polled (always due). Drives per-user cadence (domain/
            # poll_schedule.py, RunPollCycle's due-gate).
            c.execute("ALTER TABLE profiles ADD COLUMN last_poll_at TEXT")
        if "ntfy_verified_at" not in profile_cols:
            c.execute("ALTER TABLE profiles ADD COLUMN ntfy_verified_at TEXT")
        if "email_digest" not in profile_cols:
            c.execute("ALTER TABLE profiles ADD COLUMN email_digest INTEGER")
        user_cols = _table_columns(c, "users")
        if "openrouter_key" not in user_cols:
            c.execute("ALTER TABLE users ADD COLUMN openrouter_key TEXT")
        if "openrouter_key_hash" not in user_cols:
            c.execute("ALTER TABLE users ADD COLUMN openrouter_key_hash TEXT")
        if "openrouter_premium_key" not in user_cols:
            c.execute("ALTER TABLE users ADD COLUMN openrouter_premium_key TEXT")
        if "openrouter_premium_key_hash" not in user_cols:
            c.execute("ALTER TABLE users ADD COLUMN openrouter_premium_key_hash TEXT")
        if "is_admin" not in user_cols:
            c.execute("ALTER TABLE users ADD COLUMN is_admin INTEGER DEFAULT 0")
        if "stripe_customer_id" not in user_cols:
            c.execute("ALTER TABLE users ADD COLUMN stripe_customer_id TEXT")
        if "stripe_subscription_id" not in user_cols:
            c.execute("ALTER TABLE users ADD COLUMN stripe_subscription_id TEXT")
        if "plan" not in user_cols:
            c.execute("ALTER TABLE users ADD COLUMN plan TEXT DEFAULT 'none'")
        if "tier" not in user_cols:
            c.execute("ALTER TABLE users ADD COLUMN tier TEXT DEFAULT 'free'")
        if "trial_ends_at" not in user_cols:
            c.execute("ALTER TABLE users ADD COLUMN trial_ends_at TEXT")
        if "current_period_end" not in user_cols:
            c.execute("ALTER TABLE users ADD COLUMN current_period_end TEXT")
        if "pending_tier" not in user_cols:
            c.execute("ALTER TABLE users ADD COLUMN pending_tier TEXT")
        if "tos_accepted_at" not in user_cols:
            c.execute("ALTER TABLE users ADD COLUMN tos_accepted_at TEXT")
        if "trial_used" not in user_cols:
            c.execute("ALTER TABLE users ADD COLUMN trial_used INTEGER DEFAULT 0")
        if "score_month_override" not in user_cols:
            # admin per-user monthly evaluate cap; NULL = tier default. See
            # application/set_score_limit.py + get_entitlement.py.
            c.execute("ALTER TABLE users ADD COLUMN score_month_override INTEGER")
        jobs_cols = _table_columns(c, "jobs")
        if jobs_cols and "tailor_docx_file" not in jobs_cols:
            c.execute("ALTER TABLE jobs ADD COLUMN tailor_docx_file TEXT")
        if jobs_cols and "cover_status" not in jobs_cols:
            c.execute("ALTER TABLE jobs ADD COLUMN cover_status TEXT")
        if jobs_cols and "cover_file" not in jobs_cols:
            c.execute("ALTER TABLE jobs ADD COLUMN cover_file TEXT")
        if jobs_cols and "cover_docx_file" not in jobs_cols:
            c.execute("ALTER TABLE jobs ADD COLUMN cover_docx_file TEXT")
        if jobs_cols and "fingerprint" not in jobs_cols:
            c.execute("ALTER TABLE jobs ADD COLUMN fingerprint TEXT")
        # idx_jobs_fp references the fingerprint column added just above on an
        # upgrade (or present in SCHEMA's CREATE TABLE on a fresh install) —
        # must run after that ALTER, not inside the SCHEMA executescript
        # above, or an upgrade from a pre-fingerprint db would 500 on "no
        # such column: fingerprint" the moment executescript hit this index.
        c.execute("CREATE INDEX IF NOT EXISTS idx_jobs_fp ON jobs(user_id, fingerprint)")
        history_cols = _table_columns(c, "tailor_history")
        if history_cols and "docx_filename" not in history_cols:
            c.execute("ALTER TABLE tailor_history ADD COLUMN docx_filename TEXT")
        if history_cols and "kind" not in history_cols:
            c.execute("ALTER TABLE tailor_history "
                      "ADD COLUMN kind TEXT NOT NULL DEFAULT 'resume'")
        # One-time backfill: cover letters shipped after resume tailoring, so
        # users who had already opted into tailoring get cover letters on too.
        # Marker (kept in the poll_state KV table) makes this run exactly
        # once — a user who later turns cover letters off stays off.
        if not c.execute("SELECT 1 FROM poll_state "
                         "WHERE key='migration:cover_from_tailor'").fetchone():
            c.execute("UPDATE profiles SET cover_letter=1 WHERE tailor_resume=1")
            c.execute("INSERT INTO poll_state (key, value) "
                      "VALUES ('migration:cover_from_tailor', 'done')")
