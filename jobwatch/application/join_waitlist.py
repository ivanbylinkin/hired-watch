"""Add an address to the public-beta waitlist.

Idempotent and leak-free: joining with an address that's already on the
list returns ok=True with the same response as a first join, so the form
can't be used to probe who has already signed up. Rate limiting is
transport-level (per-IP, bucket "waitlist") and stays in the route.

email_policy mirrors SignUp's: None (household/invite-mode deployments) skips
the disposable-domain check entirely, matching pre-existing behavior; a real
EmailPolicy (SIGNUP_MODE=open only — see container.wiring) rejects them with
the same generic message SignUp uses.
"""
import logging
import re

from ..domain.gateways import EmailPolicy
from ..domain.repositories import WaitlistRepo
from ._dto import JoinWaitlistCommand, JoinWaitlistResult

log = logging.getLogger("jobwatch.application.join_waitlist")

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
DISPOSABLE_EMAIL_MESSAGE = "Please use a permanent email address."


class JoinWaitlist:
    def __init__(self, waitlist: WaitlistRepo,
                email_policy: EmailPolicy | None = None):
        self._waitlist = waitlist
        self._email_policy = email_policy

    def execute(self, cmd: JoinWaitlistCommand) -> JoinWaitlistResult:
        email = cmd.email.strip().lower()
        if not _EMAIL_RE.match(email):
            return JoinWaitlistResult(
                ok=False, email=email,
                error="That doesn't look like an email address.")
        if self._email_policy is not None:
            domain = email.rsplit("@", 1)[-1]
            if self._email_policy.is_disposable(domain):
                return JoinWaitlistResult(
                    ok=False, email=email, error=DISPOSABLE_EMAIL_MESSAGE)
        # WaitlistRepo.add is INSERT OR IGNORE — already-listed is a silent
        # no-op, and the caller gets the same ok=True either way.
        self._waitlist.add(email)
        log.info("waitlist join: %s", email)
        return JoinWaitlistResult(ok=True, email=email)
