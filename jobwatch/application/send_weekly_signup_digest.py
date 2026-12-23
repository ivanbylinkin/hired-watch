"""Weekly operator email of new beta signups AND new feedback-widget
submissions — new user accounts, new waitlist joins, and new feedback, all
over the last 7 days. Scheduled every Monday
(infrastructure/apscheduler_runner.py cron at config.WEEKLY_SIGNUPS_HOUR_UTC,
via presentation/http/_poll_guard._guarded_weekly_signups).

Recipients: every address in config.ADMIN_EMAILS. Empty list -> logged
no-op, never an error. Skips sending (but still runs/logs) when there is
nothing new this week (no new users, waitlist joins, OR feedback), to avoid
operator inbox noise.

No new schema: reads users.created_at / waitlist.created_at /
feedback.created_at, present on both backends already (list_all() on each
repo is the single implementation shared by sqlite and postgres) — zero
migration.

Stateless by design: scans "last 7 days from now" on a fixed weekly cron
slot rather than tracking a poll_state marker (contrast
send_daily_digests.py's per-user `digest_last:{user_id}` marker) — a
slightly-overlapping window on a rare redeploy-at-the-wrong-moment is an
acceptable tradeoff for staying simple. A marker can be added later
(same poll_state KV pattern) with zero schema change if double-sends ever
prove annoying.
"""
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from ..domain.gateways import EmailSender
from ..domain.repositories import FeedbackRepo, UserRepo, WaitlistRepo

log = logging.getLogger("jobwatch.application.send_weekly_signup_digest")

_WINDOW_DAYS = 7


def _parse_created_at(value: str | None) -> datetime | None:
    """created_at is 'YYYY-MM-DD HH:MM:SS' UTC text on both backends (same
    format send_daily_digests.py compares markers against)."""
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


@dataclass
class SendWeeklySignupDigestResult:
    new_users: int = 0
    new_waitlist: int = 0
    new_feedback: int = 0
    sent: int = 0
    skipped: bool = False


class SendWeeklySignupDigest:
    def __init__(self, users: UserRepo, waitlist: WaitlistRepo,
                 feedback: FeedbackRepo, email_sender: EmailSender,
                 admin_emails: list[str], dashboard_url: str):
        self._users = users
        self._waitlist = waitlist
        self._feedback = feedback
        self._email_sender = email_sender
        self._admin_emails = admin_emails
        self._dashboard_url = dashboard_url

    def execute(self) -> SendWeeklySignupDigestResult:
        result = SendWeeklySignupDigestResult()
        if not self._admin_emails:
            log.info("weekly signups: ADMIN_EMAILS empty, skipping")
            result.skipped = True
            return result

        cutoff = datetime.now(timezone.utc) - timedelta(days=_WINDOW_DAYS)
        new_users = [u for u in self._users.list_all()
                    if (dt := _parse_created_at(u.created_at)) and dt >= cutoff]
        new_waitlist = [w for w in self._waitlist.list_all()
                        if (dt := _parse_created_at(w.created_at)) and dt >= cutoff]
        new_feedback = [f for f in self._feedback.list_all()
                        if (dt := _parse_created_at(f.created_at)) and dt >= cutoff]
        result.new_users, result.new_waitlist, result.new_feedback = (
            len(new_users), len(new_waitlist), len(new_feedback))

        if not new_users and not new_waitlist and not new_feedback:
            log.info("weekly signups: nothing new in the last %d days", _WINDOW_DAYS)
            result.skipped = True
            return result

        user_rows = [{"email": u.email, "display_name": u.display_name,
                     "created_at": u.created_at} for u in new_users]
        waitlist_rows = [{"email": w.email, "created_at": w.created_at}
                        for w in new_waitlist]
        feedback_rows = [{"message": f.message, "email": f.email,
                         "user_id": f.user_id, "page_path": f.page_path,
                         "created_at": f.created_at} for f in new_feedback]
        for admin_email in self._admin_emails:
            try:
                if self._email_sender.send_weekly_signups(
                        admin_email, user_rows, waitlist_rows, feedback_rows,
                        self._dashboard_url):
                    result.sent += 1
                else:
                    log.warning("weekly signups email failed to send to %s", admin_email)
            except Exception:
                log.exception("weekly signups email crashed for admin %s", admin_email)
        log.info("weekly signups: %d new users, %d new waitlist, %d new feedback, "
                 "sent to %d/%d admins", result.new_users, result.new_waitlist,
                 result.new_feedback, result.sent, len(self._admin_emails))
        return result
