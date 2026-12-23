"""Invite an address: mint a one-time signup token and email a signup link
that bypasses the beta user cap. The address need not already be on the
waitlist — execute() upserts it first, so an admin can invite anyone directly.

Why the token hash lives on the waitlist row (waitlist.invite_token_hash)
rather than in email_tokens: email_tokens rows reference a user_id, and an
invitee has no account yet — there is no user_id to attach the token to.
The waitlist row *is* the invitee's identity pre-signup, so it carries the
sha256 of the raw token; SignUp validates a presented token against the
row matching the signup email (single-use — the row is removed on
successful redemption).

Re-inviting is allowed and rotates the token: mark_invited overwrites
invited_at + invite_token_hash, so only the newest emailed link works.

`app_base_url` is injected by wiring (application never reads config).
"""
import logging

from ..domain.gateways import EmailSender
from ..domain.repositories import WaitlistRepo
from ._dto import InviteFromWaitlistCommand, InviteFromWaitlistResult
from ._security import generate_raw_token, sha256

log = logging.getLogger("jobwatch.application.invite_from_waitlist")


class InviteFromWaitlist:
    def __init__(self, waitlist: WaitlistRepo, email_sender: EmailSender,
                app_base_url: str):
        self._waitlist = waitlist
        self._email_sender = email_sender
        self._app_base_url = app_base_url

    def execute(self, cmd: InviteFromWaitlistCommand) -> InviteFromWaitlistResult:
        email = cmd.email.strip().lower()
        # Upsert: an admin can invite an address that never joined the waitlist
        # (the "invite directly" form). add() is INSERT OR IGNORE, so an
        # already-listed address is untouched and this stays idempotent.
        self._waitlist.add(email)
        raw = generate_raw_token()
        self._waitlist.mark_invited(email, sha256(raw))
        link = f"{self._app_base_url}/signup?invite_token={raw}"
        if not self._email_sender.send_waitlist_invite(email, link):
            return InviteFromWaitlistResult(ok=False, email=email,
                                            reason="send_failed")
        log.info("waitlist invite sent: %s", email)
        return InviteFromWaitlistResult(ok=True, email=email)
