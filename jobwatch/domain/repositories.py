"""Protocols for persistence — one per db.py aggregate.

Every db.py public function maps to exactly one Protocol method below (same
params; entity types instead of dict/Row). Two db.py functions don't map to
a repo method at all — see the note under the table. A later step makes a
sqlite adapter implement these Protocols against the existing schema; app.py
and poller.py keep calling db.py directly until that adapter lands.

db.py function                  -> Protocol.method
--------------------------------------------------------------------------
create_user                     -> UserRepo.create_user
get_user_by_email               -> UserRepo.get_user_by_email
get_user                        -> UserRepo.get_user
confirm_email                   -> UserRepo.confirm_email
set_password_hash               -> UserRepo.set_password_hash
set_ntfy_topic                  -> UserRepo.set_ntfy_topic
set_action_token                -> UserRepo.set_action_token
get_openrouter_key              -> UserRepo.get_openrouter_key
set_openrouter_key              -> UserRepo.set_openrouter_key
set_plan                        -> UserRepo.set_plan
link_stripe                     -> UserRepo.link_stripe
set_admin                       -> UserRepo.set_admin
set_tos_accepted                -> UserRepo.set_tos_accepted
count_users                     -> UserRepo.count_users
create_session                  -> SessionRepo.create_session
get_session_user                -> SessionRepo.get_session_user
delete_session                  -> SessionRepo.delete_session
delete_user_sessions            -> SessionRepo.delete_user_sessions
prune_expired                   -> SessionRepo.prune_expired *
create_email_token              -> EmailTokenRepo.create_email_token
consume_email_token             -> EmailTokenRepo.consume_email_token
get_profile                     -> ProfileRepo.get_profile
save_profile                    -> ProfileRepo.save_profile
get_resume_md                   -> ProfileRepo.get_resume_md
save_resume_md                  -> ProfileRepo.save_resume_md
list_pollable_profiles          -> ProfileRepo.list_pollable_profiles
set_scrape_cursor               -> ProfileRepo.set_scrape_cursor
set_poll_skip_until             -> ProfileRepo.set_poll_skip_until
get_poll_skip_until             -> ProfileRepo.get_poll_skip_until
is_seen                         -> JobRepo.is_seen
insert_job                      -> JobRepo.insert_job
set_score                       -> JobRepo.set_score
list_jobs                       -> JobRepo.list_jobs
list_unscored                   -> JobRepo.list_unscored
mark_notified                   -> JobRepo.mark_notified
get_job                         -> JobRepo.get_job
set_tailor_status               -> JobRepo.set_tailor_status
set_cover_status                -> JobRepo.set_cover_status
bump_usage                      -> UsageRepo.bump_usage
add_tailor_result               -> TailorHistoryRepo.add_tailor_result
pdf_owner                       -> TailorHistoryRepo.pdf_owner
pdf_meta                        -> TailorHistoryRepo.pdf_meta
docx_owner                      -> TailorHistoryRepo.docx_owner
get_tailor_history              -> TailorHistoryRepo.get_tailor_history
get_cycle_state                 -> PollStateRepo.get_cycle_state
set_cycle_state                 -> PollStateRepo.set_cycle_state
set_user_status                 -> PollStateRepo.set_user_status
load_all_user_status            -> PollStateRepo.load_all_user_status
reset_all_user_status           -> PollStateRepo.reset_all_user_status
(new in Phase 0, no legacy db.py equivalent) -> WaitlistRepo.add/get/
                                    list_all/mark_invited/remove
(new in Phase 0, no legacy db.py equivalent) -> StripeEventRepo.record
(new in Phase A, no legacy db.py equivalent) -> UserRepo.get_by_stripe_customer
(new in Phase D, no legacy db.py equivalent) -> UserRepo.delete,
    EmailTokenRepo.delete_for_user, ProfileRepo.delete_for_user,
    JobRepo.list_all_for_user/delete_for_user,
    UsageRepo.list_for_user/delete_for_user,
    TailorHistoryRepo.list_for_user/delete_for_user,
    PollStateRepo.delete_user_keys — account deletion (application/
    delete_account.py) and export (application/export_account.py)
(new in Phase E, no legacy db.py equivalent) -> UserRepo.list_all/set_active
    — the admin panel (application/list_users_admin.py, set_user_active.py)
(new for the daily digest, no legacy db.py equivalent) ->
    ProfileRepo.set_ntfy_verified, JobRepo.jobs_since,
    PollStateRepo.get_kv/set_kv — application/send_daily_digests.py and
    the /api/ntfy/test verification tracking

* prune_expired also deletes expired email_tokens rows in the same call;
  kept on SessionRepo (it's the caller-facing "sweep stale auth state"
  operation) rather than duplicated onto EmailTokenRepo.

Not mapped:
  init()            - schema bootstrap + column migrations; an infrastructure
                       concern (CREATE TABLE/ALTER TABLE), not a repository
                       operation on an aggregate. Lands in the sqlite adapter
                       module itself, not a Protocol.
  conn()/_table_columns() - private connection/reflection helpers, never
                       called outside db.py.
"""
from typing import Protocol

from .entities import (FeedbackEntry, Job, Profile, TailorHistoryEntry,
                       UsageRecord, User, WaitlistEntry)


class UserRepo(Protocol):
    """Accounts (users table)."""

    def create_user(self, user_id: str, email: str, password_hash: str,
                    display_name: str, ntfy_topic: str,
                    action_token: str) -> None:
        """Insert the user row and its (default) profile row, same as
        db.create_user's paired INSERTs."""
        ...

    def get_user_by_email(self, email: str) -> User | None: ...
    def get_user(self, user_id: str) -> User | None: ...
    def confirm_email(self, user_id: str) -> None: ...
    def set_password_hash(self, user_id: str, password_hash: str) -> None: ...
    def set_ntfy_topic(self, user_id: str, topic: str) -> None: ...
    def set_action_token(self, user_id: str, token: str) -> None: ...
    def get_openrouter_key(self, user_id: str) -> str | None: ...
    def set_openrouter_key(self, user_id: str, key: str, key_hash: str) -> None: ...

    def set_plan(self, user_id: str, plan: str, trial_ends_at: str | None,
                current_period_end: str | None) -> None:
        """Update billing plan state, as synced from a Stripe webhook."""
        ...

    def set_tier(self, user_id: str, tier: str) -> None:
        """Update the paid product tier (free/basic/premium), as derived
        from the subscription's price in a Stripe webhook."""
        ...

    def set_pending_tier(self, user_id: str, tier: str | None) -> None:
        """Record (or clear, with None) a tier the user has scheduled to
        switch to at the next billing cycle — a deferred downgrade/cancel.
        Display-only; the actual switch is owned by Stripe (subscription
        schedule / cancel_at_period_end)."""
        ...

    def set_trial_used(self, user_id: str) -> None:
        """Mark (idempotently, to 1) that this account has consumed a free
        trial, so a later re-subscribe Checkout is created without one. Set
        from the subscription webhook the first time a trialing status (or a
        trial_end date) is observed. See application/handle_stripe_event.py."""
        ...

    def link_stripe(self, user_id: str, customer_id: str,
                    subscription_id: str) -> None:
        """Attach the Stripe customer/subscription ids to this user, once
        checkout completes."""
        ...

    def get_by_stripe_customer(self, customer_id: str) -> User | None:
        """Look up a user by their Stripe customer id — subscription
        webhooks (customer.subscription.updated/.deleted) carry the
        customer, not our user_id, so this is how HandleStripeEvent finds
        the account to update."""
        ...

    def set_score_month_override(self, user_id: str, value: int | None) -> None:
        """Admin per-user override of the monthly evaluate cap
        (limits["score_month"]); None clears it back to the tier default.
        Applied in application/get_entitlement.py. See set_score_limit.py."""
        ...

    def set_admin(self, user_id: str, is_admin: bool) -> None: ...
    def set_tos_accepted(self, user_id: str) -> None: ...

    def set_active(self, user_id: str, active: bool) -> None:
        """Flip is_active — the admin disable/enable action. Already
        honored everywhere a session is resolved (SessionRepo.
        get_session_user's `AND u.is_active=1` join), so disabling alone
        blocks future logins; SetUserActive additionally kills live
        sessions for immediate lockout."""
        ...

    def count_users(self) -> int:
        """Total account count, for the beta-cap signup check."""
        ...

    def list_all(self) -> list[User]:
        """Every account, oldest first — the admin panel's user table (no
        pagination; see the plan's small-user-count assumption)."""
        ...

    def delete(self, user_id: str) -> None:
        """Delete the users row itself — the last step of account deletion,
        once every other table's rows/files/external state are gone."""
        ...


class SessionRepo(Protocol):
    """Cookie sessions (sessions table)."""

    def create_session(self, token_hash: str, user_id: str, expires_at: str) -> None: ...

    def get_session_user(self, token_hash: str) -> User | None:
        """The user for a live (unexpired, active) session, or None."""
        ...

    def delete_session(self, token_hash: str) -> None: ...
    def delete_user_sessions(self, user_id: str) -> None: ...

    def prune_expired(self) -> None:
        """Delete expired sessions AND expired email tokens (see module note)."""
        ...


class EmailTokenRepo(Protocol):
    """Single-use confirm/reset tokens (email_tokens table)."""

    def create_email_token(self, token_hash: str, user_id: str, purpose: str,
                           expires_at: str) -> None: ...

    def consume_email_token(self, token_hash: str, purpose: str) -> str | None:
        """Single-use: returns user_id and marks used, or None if
        invalid/expired/already-used."""
        ...

    def delete_for_user(self, user_id: str) -> None:
        """Delete every confirm/reset token row for this user (account
        deletion — prune_expired only clears expired rows, not live ones)."""
        ...


class ProfileRepo(Protocol):
    """Per-user search/scoring/tailoring settings (profiles table)."""

    def get_profile(self, user_id: str) -> Profile | None: ...

    def save_profile(self, user_id: str, fields: dict) -> None:
        """Persist the editable subset of a profile (notify_threshold,
        criteria, effort_prompt, tailor_resume, cover_letter,
        score_with_resume, max_resume_pages, searches, active,
        email_digest) — same `fields` shape app.ProfileUpdate.model_dump()
        produces today. email_digest is tri-state (None/True/False, stored
        NULL/1/0) and may be absent from `fields` (older callers), which
        reads as None/auto."""
        ...

    def get_resume_md(self, user_id: str) -> str: ...
    def save_resume_md(self, user_id: str, markdown: str) -> None: ...

    def list_pollable_profiles(self, include_skipped: bool = False) -> list[Profile]:
        """Confirmed + active users with searches set, ready for the poller.
        Users inside an active skip window (poll_skip_until in the future) are
        excluded unless include_skipped=True."""
        ...

    def set_scrape_cursor(self, user_id: str, i: int) -> None: ...

    def set_last_poll_at(self, user_id: str, iso_ts: str) -> None:
        """Stamp profiles.last_poll_at = now when a poll completes; drives
        per-user cadence (domain/poll_schedule.py, RunPollCycle's due-gate)."""
        ...

    def set_poll_skip_until(self, user_id: str, iso_ts: str | None) -> None:
        """Set profiles.poll_skip_until (naive-local ISO) = when scheduled
        polling resumes; None clears the skip. See domain/poll_skip.py."""
        ...

    def get_poll_skip_until(self, user_id: str) -> str | None: ...

    def set_ntfy_verified(self, user_id: str) -> None:
        """Stamp profiles.ntfy_verified_at = now — called only when a
        /api/ntfy/test publish actually succeeded (application/
        send_test_notification.py). A failed test leaves the column
        untouched, so the daily digest's "auto" mode (email iff ntfy was
        never verified) keeps emailing until a test really lands."""
        ...

    def delete_for_user(self, user_id: str) -> None:
        """Delete this user's profiles row (account deletion)."""
        ...


class JobRepo(Protocol):
    """Scraped jobs, per user (jobs table)."""

    def is_seen(self, user_id: str, job_id: str) -> bool: ...

    def stats_for_user(self, user_id: str, month_prefix: str) -> dict:
        """Lifetime + current-month counts of evaluated (score IS NOT NULL)
        and notified jobs, keyed 'eval_total'/'eval_month'/'notif_total'/
        'notif_month'. `month_prefix` is 'YYYY-MM%' matched against first_seen.
        Backs the admin panel's per-user stats (application/list_users_admin.py)."""
        ...

    def insert_job(self, user_id: str, job: dict) -> None:
        """INSERT OR IGNORE — a race with another poll pass silently no-ops."""
        ...

    def set_score(self, user_id: str, job_id: str, score: int, rationale: str,
                 effort: str) -> None: ...

    def list_jobs(self, user_id: str, min_score: int = 0, limit: int = 500,
                 q: str = "", tailored_only: bool = False) -> list[Job]: ...

    def list_unscored(self, user_id: str) -> list[Job]:
        """Jobs with score IS NULL or score < 0 (never scored, or failed)."""
        ...

    def mark_notified(self, user_id: str, job_id: str) -> None: ...
    def get_job(self, user_id: str, job_id: str) -> Job | None: ...

    def set_tailor_status(self, user_id: str, job_id: str, status: str,
                          filename: str | None = None,
                          docx_filename: str | None = None) -> None: ...

    def set_cover_status(self, user_id: str, job_id: str, status: str,
                         filename: str | None = None,
                         docx_filename: str | None = None) -> None: ...

    def list_all_for_user(self, user_id: str) -> list[Job]:
        """Every job row for this user, unfiltered by score (unlike
        list_jobs, which is the dashboard's scored/searched view) — used by
        ExportAccount (full job data) and DeleteAccount (to read the
        tailor_file/tailor_docx_file/cover_file/cover_docx_file columns
        before the rows disappear)."""
        ...

    def has_recent_fingerprint(self, user_id: str, fingerprint: str,
                               days: int = 14) -> bool:
        """True if this user already has a job row with this fingerprint
        (domain.fingerprint.compute — company+title+city) inserted within
        the last `days` days, regardless of which source/id it arrived
        under. application/poll_user.py checks this before insert_job so
        the same real-world posting surfacing from two different sources
        (different "{site}:{id}" ids, so is_seen/INSERT OR IGNORE can't
        catch it) doesn't show up twice — sources iterate in JOB_SOURCES
        order, so whichever source's result is checked first (typically the
        official API) wins and every later duplicate is skipped."""
        ...

    def jobs_since(self, user_id: str, since_iso: str,
                   min_score: int) -> list[Job]:
        """Jobs first seen strictly after `since_iso` (sqlite
        datetime('now') text format, 'YYYY-MM-DD HH:MM:SS' UTC — the same
        format jobs.first_seen is written in) with score >= min_score,
        best score first. Backs the daily email digest's "new matches
        since the last digest" window (application/send_daily_digests.py);
        unscored rows (score NULL) never match."""
        ...

    def delete_for_user(self, user_id: str) -> None:
        """Delete every job row for this user (account deletion)."""
        ...


class UsageRepo(Protocol):
    """Per-user daily quota counters (usage table)."""

    def bump_usage(self, user_id: str, kind: str, limit: int) -> bool:
        """Atomically count one use of `kind` today; False if the daily
        limit is already spent."""
        ...

    def bump_usage_monthly(self, user_id: str, kind: str, limit: int) -> bool:
        """Atomically count one use of `kind` this calendar month; False if
        the monthly limit is already spent. Backs the per-tier evaluation
        cap (Free 30 / Basic 1500 / Premium 3000 per month)."""
        ...

    def list_for_user(self, user_id: str) -> list[UsageRecord]:
        """Every (day, kind, count) row for this user — ExportAccount's
        "usage counts" section."""
        ...

    def delete_for_user(self, user_id: str) -> None:
        """Delete every usage row for this user (account deletion)."""
        ...


class TailorHistoryRepo(Protocol):
    """Generated resume/cover-letter artifacts (tailor_history table)."""

    def add_tailor_result(self, user_id: str, job_id: str, filename: str,
                          docx_filename: str | None = None,
                          kind: str = "resume") -> None: ...

    def counts_for_user(self, user_id: str, month_prefix: str) -> dict:
        """Lifetime + current-month counts of generated resumes and cover
        letters, keyed 'resume_total'/'resume_month'/'cover_total'/
        'cover_month'. `month_prefix` is 'YYYY-MM%' matched against created_at.
        Backs the admin panel's per-user stats (application/list_users_admin.py)."""
        ...

    def pdf_owner(self, filename: str) -> str | None: ...

    def pdf_meta(self, filename: str) -> dict | None:
        """user_id, kind, docx_filename, job_id for a tailored pdf — one
        lookup for the editor routes (owner check + css choice + docx
        re-render)."""
        ...

    def docx_owner(self, filename: str) -> str | None: ...

    def get_tailor_history(self, user_id: str,
                           job_ids: list[str]) -> dict[str, list[TailorHistoryEntry]]:
        """{job_id: [entries...]} newest-first."""
        ...

    def list_for_user(self, user_id: str) -> list[TailorHistoryEntry]:
        """Every tailor_history row for this user, newest-first, regardless
        of job_id (unlike get_tailor_history, which is scoped to a specific
        set of job ids for the dashboard) — used by ExportAccount and
        DeleteAccount's filename collection."""
        ...

    def delete_for_user(self, user_id: str) -> None:
        """Delete every tailor_history row for this user (account
        deletion)."""
        ...


class CostHistoryRepo(Protocol):
    """Per-user monthly LLM-cost snapshots (cost_history table). OpenRouter's
    per-user key usage resets each month, so lifetime cost is reconstructed
    from a snapshot per month (see infrastructure/sqlite/cost_history.py)."""

    def snapshot(self, user_id: str, month: str, cost: float) -> None:
        """Upsert this user's spend for `month` ('YYYY-MM'). The admin panel
        calls this with the live month-to-date figure on every load."""
        ...

    def total_for_user(self, user_id: str) -> float:
        """Lifetime cost = sum of every monthly snapshot for this user."""
        ...

    def delete_for_user(self, user_id: str) -> None:
        """Delete every cost_history row for this user (account deletion)."""
        ...


class PollStateRepo(Protocol):
    """Cycle/per-user poll progress KV store (poll_state table), so an
    interrupted cycle can resume across a restart."""

    def get_cycle_state(self) -> dict: ...
    def set_cycle_state(self, state: dict) -> None: ...
    def set_user_status(self, user_id: str, status: dict) -> None: ...

    def load_all_user_status(self) -> dict[str, dict]:
        """{user_id: status} for every 'status:*' key."""
        ...

    def reset_all_user_status(self) -> None: ...

    def delete_user_keys(self, user_id: str) -> None:
        """Delete this user's poll_state rows ('status:{user_id}' and
        'digest_last:{user_id}' today — account deletion). Named
        plural/generic rather than `delete_status` since any future
        per-user poll_state key needs the same cleanup."""
        ...

    def get_kv(self, key: str) -> dict | None:
        """Generic read of one poll_state row, for keys without a named
        accessor — today the daily digest's per-user last-run marker
        ('digest_last:{user_id}', see application/send_daily_digests.py).
        None when the key has never been written."""
        ...

    def set_kv(self, key: str, value: dict) -> None:
        """Upsert one poll_state row (see get_kv)."""
        ...

    def write_health_probe(self) -> None:
        """Round-trip a real read+write against the live db file (not just
        process liveness) for GET /health. Raises on failure — locked file,
        disk full, corrupt db — the caller (application.HealthCheck) lets
        that propagate so the route can report 503."""
        ...


class WaitlistRepo(Protocol):
    """Public-beta waitlist signups (waitlist table), collected once the
    beta user cap is reached."""

    def add(self, email: str) -> None:
        """Insert (or no-op if already present) a waitlist signup."""
        ...

    def get(self, email: str) -> WaitlistEntry | None: ...

    def list_all(self) -> list[WaitlistEntry]:
        """Every waitlist entry, oldest first (admin waitlist tab)."""
        ...

    def mark_invited(self, email: str, token_hash: str) -> None:
        """Record that an admin invited this address, with the hash of the
        one-time signup token that bypasses the beta cap."""
        ...

    def remove(self, email: str) -> None:
        """Drop a waitlist entry (e.g. once the invite is redeemed)."""
        ...


class FeedbackRepo(Protocol):
    """Beta feedback submissions (feedback table) from the site-wide
    feedback widget."""

    def add(self, message: str, user_id: str | None = None,
            email: str | None = None, page_path: str | None = None) -> None:
        """Insert one feedback row. Anonymous (user_id/email both None) is
        allowed."""
        ...

    def list_all(self) -> list[FeedbackEntry]:
        """Every feedback entry, newest first (admin feedback tab + the
        weekly digest's 7-day filter)."""
        ...


class RateCounterRepo(Protocol):
    """Durable per-(bucket, key, day) daily-cap counters (rate_events table).

    A persistent backstop behind presentation/http/_auth.py's in-memory
    rate_limited burst limiter: that limiter resets on every process restart
    and doesn't share state across workers, which is fine for "10 req/min"
    burst protection but not for a "3 signups per IP per day" cap that must
    actually hold for the whole day. Bucket names in use: "signup_ip" (per
    client IP, SIGNUP_MODE=open only) and "email_addr" (per target email
    address, both signup modes — see presentation/http/auth_routes.py)."""

    def increment(self, bucket: str, key: str, day: str, limit: int) -> bool:
        """Atomically count one event for (bucket, key, day); False if the
        daily limit is already spent (bump_usage-style: INSERT OR IGNORE the
        zero row, then a conditional UPDATE ... WHERE count < limit)."""
        ...


class StripeEventRepo(Protocol):
    """Webhook idempotency ledger (stripe_events table) — Stripe may retry
    or duplicate-deliver a webhook; this makes handling it exactly once
    per event id straightforward for callers."""

    def record(self, event_id: str) -> bool:
        """INSERT OR IGNORE semantics: True if this event id was newly
        recorded (process it), False if it was already seen (skip — it was
        already processed)."""
        ...
