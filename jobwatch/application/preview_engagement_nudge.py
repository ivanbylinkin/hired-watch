"""Render (never send) the exact email send_engagement_nudges.py would fire
for one waitlist entry or user — backs the /admin panel's "Preview" links,
so an admin can see the email before it goes out instead of trusting the
copy blind. Reuses the same reason gate and copy tables as the real sender
so a preview can never drift from what would actually be sent.

No EmailSender.send_* call is ever made here — only the preview_* render
methods, which never touch Resend (see infrastructure/resend_email.py's
_render_waitlist_nudge/_render_announcement split).
"""
from dataclasses import dataclass

from ..domain.gateways import EmailSender
from ..domain.poll_eligibility import not_pollable_reason
from ..domain.repositories import ProfileRepo, UserRepo, WaitlistRepo
from .send_engagement_nudges import ONBOARDING_NUDGE_COPY, ONBOARDING_STALL_REASONS


@dataclass
class NudgePreviewResult:
    ok: bool
    subject: str = ""
    html: str = ""
    # Why ok=False (e.g. "not an invited waitlist entry", "already pollable"),
    # or the onboarding stall reason itself when ok=True.
    reason: str = ""


class PreviewEngagementNudge:
    def __init__(self, users: UserRepo, profiles: ProfileRepo,
                 waitlist: WaitlistRepo, email_sender: EmailSender,
                 app_base_url: str, settings_url: str):
        self._users = users
        self._profiles = profiles
        self._waitlist = waitlist
        self._email_sender = email_sender
        self._app_base_url = app_base_url
        self._settings_url = settings_url

    def preview_waitlist(self, email: str) -> NudgePreviewResult:
        entry = self._waitlist.get(email.strip().lower())
        if not entry or not entry.invited_at:
            return NudgePreviewResult(ok=False, reason="not an invited waitlist entry")
        # A placeholder token — previewing must never mint/rotate a real one
        # (that would silently invalidate whatever invite link was already
        # emailed to this address).
        link = f"{self._app_base_url}/signup?invite_token=PREVIEW-TOKEN-NOT-REAL"
        subject, html, _text = self._email_sender.preview_waitlist_nudge(email, link)
        return NudgePreviewResult(ok=True, subject=subject, html=html)

    def preview_onboarding(self, user_id: str) -> NudgePreviewResult:
        user = self._users.get_user(user_id)
        if user is None:
            return NudgePreviewResult(ok=False, reason="no such user")
        prof = self._profiles.get_profile(user_id)
        reason = not_pollable_reason(user, prof)
        if reason not in ONBOARDING_STALL_REASONS:
            return NudgePreviewResult(
                ok=False, reason=reason or "already pollable — no nudge would send")
        body, cta_label = ONBOARDING_NUDGE_COPY[reason]
        subject, html, _text = self._email_sender.preview_announcement(
            user.display_name, "Finish setting up Hired Watch",
            "You're almost set up", [body], cta_label, self._settings_url)
        return NudgePreviewResult(ok=True, subject=subject, html=html, reason=reason)
