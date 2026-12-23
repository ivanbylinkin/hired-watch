"""Why the scheduled poll cycle would exclude a given user — shared by the
admin panel (application/list_users_admin.py, the "not polling" column) and
the engagement-nudge email (application/send_engagement_nudges.py, which
nudges users stuck on "no searches"/"no criteria"/profile-off before they
ever get a match).

Kept here (not duplicated in either caller) so the two stay in lockstep with
each other and with the real gate they describe.
"""
from .entities import Profile, User


def not_pollable_reason(user: User, prof: Profile | None) -> str:
    """Mirrors the WHERE clause of infrastructure/sqlite/profiles.py's
    list_pollable_profiles (the SQL is the source of truth; keep these in
    step). Order is arbitrary — the first failing gate is reported. Skip
    windows are handled separately (poll_skip.py), so they are not checked
    here. "" means the cycle polls this user."""
    if not user.is_active:
        return "account disabled"
    if not user.email_confirmed_at:
        return "email unconfirmed"
    if prof is None:
        return "no profile"
    if not prof.active:
        return "polling off (profile)"
    if not prof.searches():
        return "no searches"
    # SQL compares criteria != '' (empty string, not whitespace) — match it.
    if (prof.criteria or "") == "":
        return "no criteria"
    return ""
