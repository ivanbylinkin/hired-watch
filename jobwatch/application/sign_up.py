"""Create a new account: beta-cap gate, invite gate, input validation,
duplicate-email no-leak handling, then create the user and send the
confirmation email.

Preserves app.py's former signup_submit logic. Rate limiting (both the
in-memory per-IP burst limiter and the durable per-IP/per-address daily
caps) is transport-level and stays in the route.

Beta cap (beta_cap > 0 only; 0 = off = pre-launch behavior): once
count_users() >= beta_cap, signup requires a one-time waitlist invite
token (issued by InviteFromWaitlist). The token's sha256 must match the
waitlist row for the *same email* the account is being created with —
tokens aren't transferable between addresses — and the row is removed on
successful signup, so each token works exactly once. This applies in both
signup modes below.

signup_mode ("invite" default | "waitlist" | "open" —
container.config.SIGNUP_MODE, injected by the caller so this module stays
config-free):
  "invite"  - today's behavior, unchanged: the invite *code* (WEBHOOK_TOKEN)
              is required, no disposable-email check, no ToS requirement.
              Keeps every existing household deployment + test byte-identical.
  "waitlist"- per-user single-use invites only. A valid waitlist invite token
              for the *same email* is required on every signup (not just once
              the beta cap is reached) — there is no shared code. Like "open"
              below it also rejects disposable-domain addresses (email_policy)
              and requires tos_accepted. This is the go-forward public mode.
  "open"    - the invite code check is skipped entirely (open public signup;
              the beta cap/waitlist above still gate); email_policy (when
              not None) rejects disposable-domain addresses; tos_accepted
              must be True or signup fails like any other field error, and
              a True value is recorded via users.set_tos_accepted on create.
"""
import logging
import re
import secrets
from typing import Callable

from ..domain.gateways import EmailPolicy, EmailSender
from ..domain.repositories import (EmailTokenRepo, SessionRepo, UserRepo,
                                   WaitlistRepo)
from ._dto import SignUpCommand, SignUpResult
from ._security import (check_invite, create_session, generate_ntfy_topic,
                        generate_user_id, hash_password, new_action_token,
                        new_email_token, sha256)

log = logging.getLogger("jobwatch.application.sign_up")

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_MIN_PASSWORD_LEN = 10

BETA_FULL_MESSAGE = ("The beta is currently full — join the waitlist and "
                     "we'll email you an invite as spots open up.")
DISPOSABLE_EMAIL_MESSAGE = "Please use a permanent email address."
TOS_REQUIRED_MESSAGE = ("Please accept the Terms of Service and Privacy "
                        "Policy to continue.")
INVALID_INVITE_MESSAGE = ("This invite link is invalid or has already been "
                          "used.")


class SignUp:
    def __init__(self, users: UserRepo, email_tokens: EmailTokenRepo,
                email_sender: EmailSender, invite_code: str,
                waitlist: WaitlistRepo, beta_cap: int = 0,
                signup_mode: str = "invite",
                email_policy: EmailPolicy | None = None,
                sessions: SessionRepo | None = None,
                session_ttl_days: int = 0,
                instant_access_gate: Callable[[], bool] | None = None):
        self._users = users
        self._email_tokens = email_tokens
        self._email_sender = email_sender
        self._invite_code = invite_code
        self._waitlist = waitlist
        self._beta_cap = beta_cap
        self._signup_mode = signup_mode
        self._email_policy = email_policy
        self._sessions = sessions
        self._session_ttl_days = session_ttl_days
        # Admin-set "Instant Access Mode" (poll_state KV "instant_access_mode",
        # presentation/http/admin_routes.admin_instant_access): while a caller
        # supplies this and it returns True, ONE waitlist/cap-gated signup
        # (the call that triggered it) skips the invite-token requirement
        # entirely and is signed straight in — see the instant-access branch
        # below. Consumes one slot per True return; wiring._instant_access_try_
        # consume auto-deactivates the mode at 0 remaining.
        self._instant_access_gate = instant_access_gate

    def _valid_waitlist_token(self, email: str, raw_token: str) -> bool:
        """True iff raw_token hashes to the invite_token_hash on the
        waitlist row for this exact email."""
        entry = self._waitlist.get(email)
        if not entry or not entry.invite_token_hash:
            return False
        return secrets.compare_digest(sha256(raw_token), entry.invite_token_hash)

    def execute(self, cmd: SignUpCommand) -> SignUpResult:
        email = cmd.email.strip().lower()
        display_name = cmd.display_name.strip()

        def err(msg: str, reason: str | None = None) -> SignUpResult:
            return SignUpResult(ok=False, email=email, display_name=display_name,
                                error=msg, reason=reason)

        invited = False
        instant = False
        cap_full = (self._beta_cap > 0
                    and self._users.count_users() >= self._beta_cap)
        # A per-email single-use token is required in "waitlist" mode always,
        # and in any other mode once the beta cap is full — UNLESS admin-set
        # Instant Access Mode has a slot open, in which case this one signup
        # skips the token/waitlist requirement entirely (see
        # self._instant_access_gate's docstring in __init__). A real invite
        # token, when present and valid, still wins over instant access so a
        # legitimately-invited signup never burns a slot.
        if self._signup_mode == "waitlist" or cap_full:
            if cmd.invite_token and self._valid_waitlist_token(email, cmd.invite_token):
                invited = True
            elif self._instant_access_gate and self._instant_access_gate():
                instant = True
            else:
                # Cap-full in a non-waitlist mode: point them at the waitlist.
                # Otherwise they arrived with a bad/spent invite link.
                if cap_full and self._signup_mode != "waitlist":
                    return err(BETA_FULL_MESSAGE, reason="beta_full")
                return err(INVALID_INVITE_MESSAGE, reason="invalid_invite")

        if self._signup_mode == "invite":
            if not check_invite(cmd.invite, self._invite_code):
                return err("Invalid invite code.")
        if not _EMAIL_RE.match(email):
            return err("That doesn't look like an email address.")
        if self._email_policy is not None:
            domain = email.rsplit("@", 1)[-1]
            if self._email_policy.is_disposable(domain):
                return err(DISPOSABLE_EMAIL_MESSAGE)
        if len(cmd.password) < _MIN_PASSWORD_LEN:
            return err("Password must be at least 10 characters.")
        if not display_name:
            return err("Name is required.")
        if (self._signup_mode in ("open", "waitlist") or instant) \
                and not cmd.tos_accepted:
            return err(TOS_REQUIRED_MESSAGE)

        existing = self._users.get_user_by_email(email)
        if existing:
            # don't reveal the account exists; tell the mailbox owner instead
            self._email_sender.send_already_registered(email)
            return SignUpResult(ok=True, email=email, display_name=display_name)

        user_id = generate_user_id()
        self._users.create_user(
            user_id, email, hash_password(cmd.password), display_name,
            generate_ntfy_topic(user_id), new_action_token(user_id))
        if cmd.tos_accepted:
            self._users.set_tos_accepted(user_id)
        if invited:
            # single-use: redeeming the invite consumes the waitlist row
            self._waitlist.remove(email)
        token = new_email_token(self._email_tokens, user_id, "confirm")
        self._email_sender.send_confirmation(email, token)
        session_token = None
        if instant:
            # Instant Access Mode: sign them straight in on an unconfirmed
            # account instead of making them wait for the confirm-click —
            # the dashboard shows an "unverified email" banner until they do.
            session_token = create_session(
                self._sessions, user_id, self._session_ttl_days)
        log.info("new signup: %s (%s)%s", email, user_id,
                 " [waitlist invite]" if invited else
                 " [instant access]" if instant else "")
        return SignUpResult(ok=True, email=email, display_name=display_name,
                            created=True, session_token=session_token)
