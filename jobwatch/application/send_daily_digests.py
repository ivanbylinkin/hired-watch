"""Daily email digest of new job matches — the scheduled once-a-day sweep
(infrastructure/apscheduler_runner.py cron at config.DIGEST_HOUR_UTC, via
presentation/http/_poll_guard._guarded_digest).

Policy — a user gets a digest email iff ALL of:
  * their account is active + email-confirmed and their profile row exists
    with active=1 (paused-account safety on top of the spec's "profile
    active" — never email a disabled or unconfirmed address),
  * their digest setting allows it:
      - email_digest == 1  -> always send ("On"),
      - email_digest == 0  -> never send ("Off"),
      - email_digest IS NULL (the default, "Auto") -> send only when
        ntfy_verified_at IS NULL, i.e. push notifications were never
        confirmed working. A user whose ntfy test succeeded gets nothing
        unless they explicitly opt in — zero change for working-ntfy users.

Content: jobs first_seen since the per-user marker (poll_state KV
'digest_last:{user_id}'; first ever run scans the last 24h) with
score >= their notify threshold, best score first, capped at
_DIGEST_MAX_ROWS. An empty scan sends no email.

Marker semantics: the marker advances to the scan time after a successful
send AND after an empty scan (so the same empty window is never re-scanned);
it does NOT advance when the send itself fails, so tomorrow's digest retries
the same window instead of silently dropping those matches.

One user's failure (repo error, email exception) never stops the loop —
per-user try/except, counted in the returned Dto.
"""
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from ..domain.gateways import EmailSender
from ..domain.repositories import (JobRepo, PollStateRepo, ProfileRepo,
                                   UserRepo)

log = logging.getLogger("jobwatch.application.send_daily_digests")

# Row cap per email — a first digest after a busy scrape day shouldn't be a
# 200-row wall; the dashboard link at the bottom has the rest.
_DIGEST_MAX_ROWS = 20
# Window for a user with no marker yet (first digest ever).
_FIRST_WINDOW_HOURS = 24


def _now_iso() -> str:
    """UTC 'YYYY-MM-DD HH:MM:SS' — the same text format sqlite's
    datetime('now') writes jobs.first_seen in, so markers and first_seen
    compare correctly as strings."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


@dataclass
class SendDailyDigestsResult:
    scanned: int = 0   # every user looked at
    sent: int = 0      # digests actually emailed
    skipped: int = 0   # policy skip, empty scan, or a per-user failure


class SendDailyDigests:
    def __init__(self, users: UserRepo, profiles: ProfileRepo, jobs: JobRepo,
                 poll_state: PollStateRepo, email_sender: EmailSender,
                 dashboard_url: str):
        self._users = users
        self._profiles = profiles
        self._jobs = jobs
        self._poll_state = poll_state
        self._email_sender = email_sender
        self._dashboard_url = dashboard_url

    def execute(self) -> SendDailyDigestsResult:
        result = SendDailyDigestsResult()
        for user in self._users.list_all():
            result.scanned += 1
            try:
                if self._digest_user(user):
                    result.sent += 1
                else:
                    result.skipped += 1
            except Exception:
                log.exception("digest failed for user %s", user.id)
                result.skipped += 1
        log.info("digest run: %d scanned, %d sent, %d skipped",
                 result.scanned, result.sent, result.skipped)
        return result

    def _digest_user(self, user) -> bool:
        """Apply the policy + window for one user; True iff an email went out."""
        if not user.is_active or not user.email_confirmed_at:
            return False
        # No entitlement gate: the daily digest is a Free-tier feature, so
        # every confirmed, active, opted-in user gets it regardless of plan.
        prof = self._profiles.get_profile(user.id)
        if prof is None or not prof.active:
            return False
        wants = (prof.email_digest == 1 or
                 (prof.email_digest is None and prof.ntfy_verified_at is None))
        if not wants:
            return False

        scan_time = _now_iso()
        marker = self._poll_state.get_kv(f"digest_last:{user.id}")
        since = (marker or {}).get("at") or (
            datetime.now(timezone.utc) - timedelta(hours=_FIRST_WINDOW_HOURS)
        ).strftime("%Y-%m-%d %H:%M:%S")

        jobs = self._jobs.jobs_since(user.id, since, prof.notify_threshold)
        jobs = jobs[:_DIGEST_MAX_ROWS]
        if not jobs:
            # Advance even on an empty scan so tomorrow doesn't re-scan (and
            # a threshold change later doesn't resurface week-old jobs).
            self._poll_state.set_kv(f"digest_last:{user.id}", {"at": scan_time})
            return False

        rows = [{"title": j.title, "company": j.company, "location": j.location,
                 "url": j.url, "score": j.score} for j in jobs]
        ok = self._email_sender.send_digest(
            user.email, user.display_name, rows, self._dashboard_url)
        if ok:
            self._poll_state.set_kv(f"digest_last:{user.id}", {"at": scan_time})
            log.info("digest sent to %s: %d jobs", user.email, len(rows))
        else:
            # Send failed — leave the marker so tomorrow retries this window.
            log.warning("digest send failed for %s; window will be retried",
                        user.email)
        return ok
