"""One-off broadcast to every account — the end-of-beta "you'll move to Free
unless you upgrade" notice, and any future all-users announcement. Modeled on
send_daily_digests.py's loop: iterate users.list_all(), per-user try/except so
one failure never stops the sweep, count results.

Reaches users on both channels for coverage: an ntfy push to their personal
topic (every account has one) and a transactional email. A user counts as
`reached` if EITHER channel succeeded.

Admin-triggered and fire-and-forget (BackgroundTasks) via a process-locked
runner — see presentation/http/_poll_guard._guarded_announce and the
/admin/announce route.
"""
import logging
from dataclasses import dataclass

from ..domain.gateways import EmailSender, Notifier
from ..domain.repositories import UserRepo

log = logging.getLogger("jobwatch.application.notify_all_users")


@dataclass
class NotifyAllUsersResult:
    scanned: int = 0    # every account looked at
    reached: int = 0    # at least one channel (ntfy or email) succeeded
    skipped: int = 0    # both channels failed, or a per-user error


class NotifyAllUsers:
    def __init__(self, users: UserRepo, notifier: Notifier,
                 email_sender: EmailSender, pricing_url: str):
        self._users = users
        self._notifier = notifier
        self._email_sender = email_sender
        self._pricing_url = pricing_url

    def execute(self, title: str, body: str,
                email_subject: str = "", email_heading: str = "",
                cta_label: str = "See plans") -> NotifyAllUsersResult:
        subject = email_subject or title
        heading = email_heading or title
        result = NotifyAllUsersResult()
        for user in self._users.list_all():
            result.scanned += 1
            try:
                ntfy_ok = False
                if user.ntfy_topic:
                    ntfy_ok = self._notifier.send_simple(
                        user.ntfy_topic, title, body,
                        click_url=self._pricing_url or None)
                email_ok = False
                if user.email:
                    email_ok = self._email_sender.send_announcement(
                        user.email, user.display_name, subject, heading,
                        [body], cta_label, self._pricing_url)
                if ntfy_ok or email_ok:
                    result.reached += 1
                else:
                    result.skipped += 1
            except Exception:
                log.exception("announcement failed for user %s", user.id)
                result.skipped += 1
        log.info("announcement run: %d scanned, %d reached, %d skipped",
                 result.scanned, result.reached, result.skipped)
        return result
