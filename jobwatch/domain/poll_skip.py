"""Per-user poll skip: a nullable profiles.poll_skip_until timestamp (naive
local ISO seconds, matching last_poll_at / _poll_state.now so the due-gate and
the skip window compare on the same clock). While now < skip_until the user is
dropped from scheduled cycles (ProfileRepo.list_pollable_profiles) and mid-cycle
(PollUser's honor_skip check), then auto-resumes with no further action.

The dashboard exposes four presets, all expressed as a single resume time:
skip the current/imminent poll (~one interval), the current and next (~two
intervals), skip until a chosen calendar date, or pause indefinitely. Pause is
just a skip whose resume time is the far-future PAUSED_UNTIL sentinel, so it
rides the same column and the same is_skipped gate; it only lifts when the
user resumes (SkipPoll's "clear").

Pure functions (no I/O) so the policy is unit-testable apart from the DB."""
from datetime import date, datetime, timedelta

# Resume time stored for an open-ended pause. Far enough out that is_skipped
# holds forever in practice, and still a valid ISO stamp so every existing
# reader (fromisoformat, the admin "resumes" column) keeps working.
PAUSED_UNTIL = datetime(9999, 12, 31)


def is_skipped(skip_until: str | None, now: datetime) -> bool:
    """True while a skip window is active. Blank/unparseable -> not skipped
    (fail open: a garbled stamp must never silently freeze a user's polling
    forever)."""
    if not skip_until:
        return False
    try:
        return now < datetime.fromisoformat(skip_until)
    except (ValueError, TypeError):
        return False


def skip_current(now: datetime, interval_minutes: int) -> datetime:
    """Drop the current/imminent poll; resume after ~one interval."""
    return now + timedelta(minutes=interval_minutes)


def skip_next(now: datetime, interval_minutes: int) -> datetime:
    """Drop the current and the next poll; resume after ~two intervals."""
    return now + timedelta(minutes=2 * interval_minutes)


def skip_until_date(d: date) -> datetime:
    """Resume at the start of calendar date d (local midnight)."""
    return datetime(d.year, d.month, d.day)


def pause() -> datetime:
    """Stop polling until the user explicitly resumes."""
    return PAUSED_UNTIL


def is_paused(skip_until: str | None) -> bool:
    """True when the stored skip is the open-ended pause sentinel, so the UI
    can say "paused" instead of "skipped until 9999-12-31"."""
    if not skip_until:
        return False
    try:
        return datetime.fromisoformat(skip_until) >= PAUSED_UNTIL
    except (ValueError, TypeError):
        return False
