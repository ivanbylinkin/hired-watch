"""Engagement nudges for the two places a prospect can silently stall before
ever seeing a job match — the scheduled once-a-day sweep (infrastructure/
apscheduler_runner.py cron at config.ENGAGEMENT_NUDGE_HOUR_UTC, via
presentation/http/_poll_guard._guarded_engagement_nudges):

  1. Invited off the waitlist, never signed up. mark_invited stamped
     invited_at + a one-time token, but no account exists for that email
     `NUDGE_AFTER_DAYS` later — the invite link may have been missed, not
     just ignored. Rotates a fresh token (mark_invited overwrites, same as
     InviteFromWaitlist's own re-invite path) and re-sends.

  2. Signed up, confirmed, but never became pollable — the exact case that
     prompted this: a user who made it through signup but stalled with
     "no criteria" or "no searches" or left polling off, sitting invisible
     in the admin panel's "not polling" column indefinitely. Reuses
     domain.poll_eligibility.not_pollable_reason (the same gate the
     scheduled poll cycle and the admin panel use) so this can never nudge
     someone the cycle would actually poll.

Each address/user is nudged once, ever — poll_state KV markers
(waitlist_nudge_key/onboarding_nudge_key below), no schema migration needed
(same generic get_kv/set_kv PollStateRepo already exposes for
send_daily_digests.py's per-user marker). A repeat stall after completing
setup once and drifting back out of "pollable" is not re-nudged; that's an
acceptable tradeoff for never spamming someone who already acted.

An admin can also mute either nudge for one address/user from the /admin
panel (waitlist_optout_key/onboarding_optout_key below) — e.g. someone
support is already working with by hand. A mute is checked before sending
(and before rotating a waitlist token), so it never mutates state either.

execute() (the cron/ops path) runs both sweeps; the /admin panel instead
drives execute_waitlist()/execute_onboarding() as two independently
clickable buttons, and send_waitlist_now()/send_onboarding_now() as a
per-row "Send" action that force-sends to one address/user right now,
bypassing the after-days wait and the already-nudged marker (but never the
eligibility check — it still refuses a fully-set-up user or a signed-up
address, same as the automatic path).

One address/user's failure never stops the sweep — per-item try/except,
counted in the returned Result, same shape as send_weekly_signup_digest.py
and send_daily_digests.py.

The key-builder functions and the two onboarding-copy tables are exported
(not underscore-prefixed) so application/list_users_admin.py (the admin
table's "Onboarding" column), application/preview_engagement_nudge.py (the
"Preview" link), and presentation/http/admin_routes.py (the mute/unmute
actions) all key poll_state the same way this module does — see
application/__init__.py for the re-exports.
"""
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from ..domain.gateways import EmailSender
from ..domain.poll_eligibility import not_pollable_reason
from ..domain.repositories import PollStateRepo, ProfileRepo, UserRepo, WaitlistRepo
from ._security import generate_raw_token, sha256

log = logging.getLogger("jobwatch.application.send_engagement_nudges")


def waitlist_nudge_key(email: str) -> str:
    return f"waitlist_nudge:{email}"


def waitlist_optout_key(email: str) -> str:
    return f"waitlist_nudge_optout:{email}"


def onboarding_nudge_key(user_id: str) -> str:
    return f"onboarding_nudge:{user_id}"


def onboarding_optout_key(user_id: str) -> str:
    return f"onboarding_nudge_optout:{user_id}"


# Onboarding stalls worth nudging — states a confirmed, active user can fix
# themselves in Settings. "account disabled"/"email unconfirmed"/"no profile"
# are excluded: those aren't "stuck mid-onboarding," they're a different
# problem (or, for unconfirmed, already have their own resend-confirmation
# flow at /login).
ONBOARDING_STALL_REASONS = {"no criteria", "no searches", "polling off (profile)"}

ONBOARDING_NUDGE_COPY = {
    "no criteria": (
        "You're signed up, but you haven't set your fit criteria yet — "
        "without it the scorer has nothing to judge postings against, so "
        "you won't get any matches.",
        "Set your fit criteria",
    ),
    "no searches": (
        "You're signed up, but you haven't added a search yet — add at "
        "least one search term (and a location, if you want one) so there's "
        "something to poll.",
        "Add a search",
    ),
    "polling off (profile)": (
        "You're signed up, but polling is switched off in your settings — "
        "flip it back on whenever you're ready to start getting matches.",
        "Turn polling back on",
    ),
}


def _parse_dt(value: str | None) -> datetime | None:
    """Both waitlist.invited_at and users.created_at are sqlite
    'YYYY-MM-DD HH:MM:SS' UTC text (see send_weekly_signup_digest.py's
    identical helper)."""
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


@dataclass
class SendEngagementNudgesResult:
    waitlist_checked: int = 0
    waitlist_nudged: int = 0
    onboarding_checked: int = 0
    onboarding_nudged: int = 0


class SendEngagementNudges:
    def __init__(self, users: UserRepo, profiles: ProfileRepo,
                 waitlist: WaitlistRepo, poll_state: PollStateRepo,
                 email_sender: EmailSender, app_base_url: str,
                 settings_url: str, nudge_after_days: int = 3):
        self._users = users
        self._profiles = profiles
        self._waitlist = waitlist
        self._poll_state = poll_state
        self._email_sender = email_sender
        self._app_base_url = app_base_url
        # The onboarding nudge's CTA — Settings (Criteria/Searches tabs),
        # not the bare dashboard, since that's exactly where the fix lives.
        self._settings_url = settings_url
        self._after = timedelta(days=nudge_after_days)

    def execute(self) -> SendEngagementNudgesResult:
        """Both sweeps — the cron's (and the ops escape hatch's) entry
        point. The /admin panel drives execute_waitlist()/
        execute_onboarding() separately instead, so an admin can run (or
        watch the effect of muting) one audience without touching the other."""
        wl = self.execute_waitlist()
        ob = self.execute_onboarding()
        return SendEngagementNudgesResult(
            waitlist_checked=wl.waitlist_checked, waitlist_nudged=wl.waitlist_nudged,
            onboarding_checked=ob.onboarding_checked, onboarding_nudged=ob.onboarding_nudged)

    def execute_waitlist(self) -> SendEngagementNudgesResult:
        """Every invited-but-not-signed-up address due for a nudge — the
        /admin panel's "Send waitlist nudges now" button, and half of
        execute()."""
        result = SendEngagementNudgesResult()
        now = datetime.now(timezone.utc)
        for entry in self._waitlist.list_all():
            if not entry.invited_at:
                continue  # never invited — nothing to nudge
            result.waitlist_checked += 1
            try:
                if self._nudge_waitlist(entry, now):
                    result.waitlist_nudged += 1
            except Exception:
                log.exception("waitlist nudge failed for %s", entry.email)
        log.info("waitlist nudges: %d/%d sent",
                 result.waitlist_nudged, result.waitlist_checked)
        return result

    def execute_onboarding(self) -> SendEngagementNudgesResult:
        """Every stalled, confirmed user due for a nudge — the /admin
        panel's "Send onboarding nudges now" button, and the other half of
        execute()."""
        result = SendEngagementNudgesResult()
        now = datetime.now(timezone.utc)
        for user in self._users.list_all():
            if not user.is_active or not user.email_confirmed_at:
                continue
            result.onboarding_checked += 1
            try:
                if self._nudge_onboarding(user, now):
                    result.onboarding_nudged += 1
            except Exception:
                log.exception("onboarding nudge failed for user %s", user.id)
        log.info("onboarding nudges: %d/%d sent",
                 result.onboarding_nudged, result.onboarding_checked)
        return result

    def send_waitlist_now(self, email: str) -> tuple[bool, str]:
        """Force-send the waitlist nudge to ONE address right now — the
        /admin panel's per-row "Send" button. Unlike the automatic sweep,
        this ignores the after-days wait AND the "already nudged once"
        marker (an explicit click is the point of a manual resend) but
        still refuses to send anywhere the automatic sweep never would:
        not invited, or already signed up. Returns (ok, why-not)."""
        entry = self._waitlist.get(email.strip().lower())
        if not entry or not entry.invited_at:
            return False, "not an invited waitlist entry"
        if self._users.get_user_by_email(entry.email) is not None:
            return False, "already signed up"
        ok = self._send_waitlist(entry, datetime.now(timezone.utc))
        return (ok, "" if ok else "send failed")

    def send_onboarding_now(self, user_id: str) -> tuple[bool, str]:
        """Force-send the onboarding nudge to ONE user right now — the
        /admin panel's per-row "Send" button. Like send_waitlist_now, skips
        the after-days wait and the "already nudged once" marker, but still
        requires the user to actually be in a nudge-worthy stall (sending
        "you have no criteria set" to someone who's fully set up would be
        nonsense). Returns (ok, why-not)."""
        user = self._users.get_user(user_id)
        if user is None:
            return False, "no such user"
        prof = self._profiles.get_profile(user_id)
        reason = not_pollable_reason(user, prof)
        if reason not in ONBOARDING_STALL_REASONS:
            return False, reason or "already pollable — nothing to nudge"
        ok = self._send_onboarding(user, datetime.now(timezone.utc), reason)
        return (ok, "" if ok else "send failed")

    def _nudge_waitlist(self, entry, now: datetime) -> bool:
        """The automatic sweep's gate for one waitlist entry: age, already-
        signed-up, mute, and already-nudged — then _send_waitlist."""
        invited = _parse_dt(entry.invited_at)
        if not invited or now - invited < self._after:
            return False
        if self._users.get_user_by_email(entry.email) is not None:
            return False  # they signed up — nothing to nudge
        if (self._poll_state.get_kv(waitlist_optout_key(entry.email)) or {}).get("on"):
            return False  # admin-muted
        if self._poll_state.get_kv(waitlist_nudge_key(entry.email)) is not None:
            return False  # already nudged once
        return self._send_waitlist(entry, now)

    def _send_waitlist(self, entry, now: datetime) -> bool:
        """Actually rotate a token and send — shared by the automatic gate
        (_nudge_waitlist) and the manual force-send (send_waitlist_now)."""
        raw = generate_raw_token()
        self._waitlist.mark_invited(entry.email, sha256(raw))
        link = f"{self._app_base_url}/signup?invite_token={raw}"
        ok = self._email_sender.send_waitlist_nudge(entry.email, link)
        if not ok:
            log.warning("waitlist nudge send failed for %s", entry.email)
            return False
        self._poll_state.set_kv(
            waitlist_nudge_key(entry.email), {"at": now.strftime("%Y-%m-%d %H:%M:%S")})
        log.info("waitlist nudge sent: %s", entry.email)
        return True

    def _nudge_onboarding(self, user, now: datetime) -> bool:
        """The automatic sweep's gate for one user: age, stall reason, mute,
        and already-nudged — then _send_onboarding."""
        created = _parse_dt(user.created_at)
        if not created or now - created < self._after:
            return False
        prof = self._profiles.get_profile(user.id)
        reason = not_pollable_reason(user, prof)
        if reason not in ONBOARDING_STALL_REASONS:
            return False
        if (self._poll_state.get_kv(onboarding_optout_key(user.id)) or {}).get("on"):
            return False  # admin-muted
        if self._poll_state.get_kv(onboarding_nudge_key(user.id)) is not None:
            return False  # already nudged once
        return self._send_onboarding(user, now, reason)

    def _send_onboarding(self, user, now: datetime, reason: str) -> bool:
        """Actually send — shared by the automatic gate (_nudge_onboarding)
        and the manual force-send (send_onboarding_now)."""
        body, cta_label = ONBOARDING_NUDGE_COPY[reason]
        ok = self._email_sender.send_announcement(
            user.email, user.display_name,
            subject="Finish setting up Hired Watch",
            heading="You're almost set up",
            paragraphs=[body],
            cta_label=cta_label, cta_url=self._settings_url)
        if not ok:
            log.warning("onboarding nudge send failed for %s", user.email)
            return False
        self._poll_state.set_kv(
            onboarding_nudge_key(user.id),
            {"at": now.strftime("%Y-%m-%d %H:%M:%S"), "reason": reason})
        log.info("onboarding nudge sent to %s: %s", user.email, reason)
        return True
