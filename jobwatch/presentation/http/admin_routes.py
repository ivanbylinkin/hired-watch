"""The /admin panel: GET renders the user + waitlist + feedback tables, every mutating
action is a plain form POST that redirects back to /admin with a flash
message (see presentation/html/admin_ui.py's module docstring for why —
matches the house no-JS-needed style). Every route here is behind
require_admin (404 for a non-admin, redirect-to-login for anonymous — see
_auth.require_admin's docstring).

Self-guard: an admin can't disable or delete their own account (would be an
instant, unrecoverable lockout with no other admin necessarily available) —
checked here in the route, not in the use cases themselves, since "can't
act on yourself" is specific to *this* caller (an admin acting on another
account), not a rule SetUserActive/DeleteAccount should enforce for every
caller.
"""
import logging
from datetime import datetime
from urllib.parse import quote

from fastapi import APIRouter, BackgroundTasks, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from ... import application
from ...container import config, sunset, wiring
from ..html import admin_ui
from ._auth import require_admin
from ._poll_guard import (_guarded_announce, _guarded_onboarding_nudges,
                          _guarded_poll, _guarded_waitlist_nudges)

router = APIRouter()
log = logging.getLogger("jobwatch.presentation.admin_routes")


def _redirect(msg: str, kind: str = "ok") -> RedirectResponse:
    return RedirectResponse(f"/admin?flash={quote(msg)}&kind={kind}", status_code=303)


@router.get("/admin", response_class=HTMLResponse)
def admin_page(request: Request, flash: str = "", kind: str = ""):
    admin = require_admin(request)
    rows = wiring.list_users_admin.execute(include_spend=True)
    waitlist = wiring.waitlist.list_all()
    feedback = wiring.feedback.list_all()
    wave = wiring.poll_state.get_kv("waitlist_wave") or {}
    beta = wiring.poll_state.get_kv("beta_mode") or {}
    instant = wiring.poll_state.get_kv("instant_access_mode") or {}
    # Waitlist-nudge state per invited entry (sent-at + admin mute), for the
    # "Nudge" column — computed here rather than in ListUsersAdmin since the
    # waitlist table isn't behind a use case (see admin_page's docstring
    # precedent: waitlist_wave/beta_mode are also read as raw poll_state KV
    # at the route). Uninvited entries have nothing to nudge, so skip them.
    wl_nudges = {}
    for entry in waitlist:
        if not entry.invited_at:
            continue
        sent = wiring.poll_state.get_kv(application.waitlist_nudge_key(entry.email))
        muted = bool((wiring.poll_state.get_kv(
            application.waitlist_optout_key(entry.email)) or {}).get("on"))
        wl_nudges[entry.email] = {"sent_at": (sent or {}).get("at"), "muted": muted}
    return HTMLResponse(admin_ui.render_admin(
        admin, rows, waitlist, wave, flash, kind, beta=beta, feedback=feedback,
        wl_nudges=wl_nudges, nudge_hour_utc=config.ENGAGEMENT_NUDGE_HOUR_UTC,
        instant=instant))


@router.post("/admin/users/{user_id}/disable")
def admin_disable_user(user_id: str, request: Request):
    admin = require_admin(request)
    if user_id == admin["id"]:
        return _redirect("You cannot disable your own account.", "error")
    wiring.set_user_active.execute(user_id, False)
    log.info("admin %s disabled user %s", admin["email"], user_id)
    return _redirect(f"Disabled {user_id}.")


@router.post("/admin/users/{user_id}/enable")
def admin_enable_user(user_id: str, request: Request):
    admin = require_admin(request)
    wiring.set_user_active.execute(user_id, True)
    log.info("admin %s enabled user %s", admin["email"], user_id)
    return _redirect(f"Enabled {user_id}.")


@router.post("/admin/users/{user_id}/comp")
def admin_comp_user(user_id: str, request: Request):
    admin = require_admin(request)
    wiring.comp_user.execute(user_id)
    log.info("admin %s comped user %s", admin["email"], user_id)
    return _redirect(f"Comped {user_id}.")


@router.post("/admin/users/{user_id}/score-limit")
def admin_set_score_limit(user_id: str, request: Request, limit: str = Form("")):
    """Set (or clear) this user's monthly evaluate-cap override. Empty field or
    a non-positive number clears it back to the tier default."""
    admin = require_admin(request)
    raw = limit.strip()
    try:
        value = int(raw) if raw else None
    except ValueError:
        return _redirect("Evaluate limit must be a whole number.", "error")
    wiring.set_score_limit.execute(user_id, value)
    if value is None or value <= 0:
        log.info("admin %s cleared eval-limit override for %s", admin["email"], user_id)
        return _redirect(f"Reset {user_id} to the tier default evaluate cap.")
    log.info("admin %s set eval-limit override %d for %s", admin["email"], value, user_id)
    return _redirect(f"Set {user_id} monthly evaluate cap to {value:,}.")


@router.get("/admin/users/{user_id}/nudge-preview", response_class=HTMLResponse)
def admin_preview_onboarding_nudge(user_id: str, request: Request):
    """Render the exact onboarding-nudge email send_engagement_nudges.py
    would send this user right now — never sends anything. 404s (with a
    plain-text reason) if the user isn't currently in a stalled onboarding
    state, since no nudge would fire for them either."""
    require_admin(request)
    result = wiring.preview_engagement_nudge.preview_onboarding(user_id)
    if not result.ok:
        return HTMLResponse(
            f"<p>No onboarding nudge would send for this user: {result.reason}.</p>",
            status_code=404)
    return HTMLResponse(result.html)


@router.post("/admin/users/{user_id}/nudge-send")
def admin_send_onboarding_nudge(user_id: str, request: Request):
    """Force-send the onboarding nudge to ONE user right now — bypasses the
    after-days wait and the already-nudged marker (application/
    send_engagement_nudges.py's send_onboarding_now), but still refuses to
    send if the user isn't actually in a nudge-worthy stall."""
    admin = require_admin(request)
    ok, reason = wiring.send_engagement_nudges.send_onboarding_now(user_id)
    if not ok:
        return _redirect(f"Didn't send to {user_id}: {reason}.", "error")
    log.info("admin %s sent an onboarding nudge to %s", admin["email"], user_id)
    return _redirect(f"Sent onboarding nudge to {user_id}.")


@router.post("/admin/users/{user_id}/nudge-mute")
def admin_mute_onboarding_nudge(user_id: str, request: Request):
    admin = require_admin(request)
    wiring.poll_state.set_kv(application.onboarding_optout_key(user_id), {"on": True})
    log.info("admin %s muted onboarding nudges for %s", admin["email"], user_id)
    return _redirect(f"Muted onboarding nudges for {user_id}.")


@router.post("/admin/users/{user_id}/nudge-unmute")
def admin_unmute_onboarding_nudge(user_id: str, request: Request):
    admin = require_admin(request)
    wiring.poll_state.set_kv(application.onboarding_optout_key(user_id), {"on": False})
    log.info("admin %s unmuted onboarding nudges for %s", admin["email"], user_id)
    return _redirect(f"Unmuted onboarding nudges for {user_id}.")


@router.post("/admin/users/{user_id}/delete")
def admin_delete_user(user_id: str, request: Request):
    admin = require_admin(request)
    if user_id == admin["id"]:
        return _redirect("You cannot delete your own account.", "error")
    result = wiring.delete_account.execute(
        application.DeleteAccountCommand(user_id=user_id, force=True))
    if not result.ok:
        return _redirect(f"Delete failed: no such user {user_id}.", "error")
    log.info("admin %s deleted user %s", admin["email"], user_id)
    return _redirect(f"Deleted {user_id}.")


@router.post("/admin/users/{user_id}/poll")
def admin_poll_user(user_id: str, request: Request, background: BackgroundTasks):
    admin = require_admin(request)
    # Same per-user "run now" as the user's own button: ignores pause, skips
    # non-pollable users (application/poll_user_now.py).
    background.add_task(wiring.poll_user_now.execute, user_id)
    log.info("admin %s kicked off poll for user %s", admin["email"], user_id)
    return _redirect(f"Polling {user_id}…")


@router.post("/admin/poll/run")
def admin_poll_run(request: Request, background: BackgroundTasks):
    admin = require_admin(request)
    # Same process-locked full cycle the scheduler and ops /poll run.
    background.add_task(_guarded_poll)
    log.info("admin %s kicked off a full poll cycle", admin["email"])
    return _redirect("Poll cycle started…")


@router.post("/admin/nudges/run-onboarding")
def admin_nudges_run_onboarding(request: Request, background: BackgroundTasks):
    """Manual trigger for JUST the onboarding-nudge half of the sweep
    (application/send_engagement_nudges.py execute_onboarding) — the
    intended way to run it during beta, where ENGAGEMENT_NUDGE_HOUR_UTC
    defaults to -1 (auto-cron off) so nothing goes out to a real user
    without a click. Separate from the waitlist button below so either
    audience can be run (or left alone) independently."""
    admin = require_admin(request)
    background.add_task(_guarded_onboarding_nudges)
    log.info("admin %s kicked off the onboarding-nudge sweep", admin["email"])
    return _redirect("Onboarding nudges started…")


@router.post("/admin/nudges/run-waitlist")
def admin_nudges_run_waitlist(request: Request, background: BackgroundTasks):
    """Manual trigger for JUST the waitlist-nudge half of the sweep — see
    admin_nudges_run_onboarding's docstring."""
    admin = require_admin(request)
    background.add_task(_guarded_waitlist_nudges)
    log.info("admin %s kicked off the waitlist-nudge sweep", admin["email"])
    return _redirect("Waitlist nudges started…")


@router.post("/admin/waitlist/invite")
def admin_waitlist_invite(request: Request, email: str = Form("")):
    admin = require_admin(request)
    result = wiring.invite_from_waitlist.execute(
        application.InviteFromWaitlistCommand(email=email))
    if not result.ok:
        return _redirect(f"Invite failed for {result.email}: {result.reason}.", "error")
    log.info("admin %s invited waitlist entry %s", admin["email"], result.email)
    return _redirect(f"Invited {result.email}.")


@router.post("/admin/waitlist/remove")
def admin_waitlist_remove(request: Request, email: str = Form("")):
    admin = require_admin(request)
    norm = email.strip().lower()
    wiring.waitlist.remove(norm)
    log.info("admin %s removed waitlist entry %s", admin["email"], norm)
    return _redirect(f"Removed {norm} from the waitlist.")


@router.get("/admin/waitlist/nudge-preview", response_class=HTMLResponse)
def admin_preview_waitlist_nudge(request: Request, email: str = ""):
    """Render the exact waitlist-nudge reminder send_engagement_nudges.py
    would send this address right now — never sends anything, and never
    rotates the real invite token (see PreviewEngagementNudge.preview_waitlist)."""
    require_admin(request)
    result = wiring.preview_engagement_nudge.preview_waitlist(email)
    if not result.ok:
        return HTMLResponse(
            f"<p>No waitlist nudge would send for this address: {result.reason}.</p>",
            status_code=404)
    return HTMLResponse(result.html)


@router.post("/admin/waitlist/nudge-send")
def admin_send_waitlist_nudge(request: Request, email: str = Form("")):
    """Force-send the waitlist nudge to ONE address right now — bypasses the
    after-days wait and the already-nudged marker (send_waitlist_now), but
    still refuses an uninvited or already-signed-up address. Rotates a real
    fresh token (unlike Preview, which never mutates state)."""
    admin = require_admin(request)
    norm = email.strip().lower()
    ok, reason = wiring.send_engagement_nudges.send_waitlist_now(norm)
    if not ok:
        return _redirect(f"Didn't send to {norm}: {reason}.", "error")
    log.info("admin %s sent a waitlist nudge to %s", admin["email"], norm)
    return _redirect(f"Sent waitlist nudge to {norm}.")


@router.post("/admin/waitlist/nudge-mute")
def admin_mute_waitlist_nudge(request: Request, email: str = Form("")):
    admin = require_admin(request)
    norm = email.strip().lower()
    wiring.poll_state.set_kv(application.waitlist_optout_key(norm), {"on": True})
    log.info("admin %s muted waitlist nudges for %s", admin["email"], norm)
    return _redirect(f"Muted waitlist nudges for {norm}.")


@router.post("/admin/waitlist/nudge-unmute")
def admin_unmute_waitlist_nudge(request: Request, email: str = Form("")):
    admin = require_admin(request)
    norm = email.strip().lower()
    wiring.poll_state.set_kv(application.waitlist_optout_key(norm), {"on": False})
    log.info("admin %s unmuted waitlist nudges for %s", admin["email"], norm)
    return _redirect(f"Unmuted waitlist nudges for {norm}.")


@router.post("/admin/waitlist/wave")
def admin_waitlist_wave(request: Request, next_wave_at: str = Form(""),
                        spots: str = Form(""), note: str = Form("")):
    """Set (or clear) the next-invite-wave countdown shown on the waitlist
    page and the waitlist-mode landing hero — stored as a single poll_state KV
    row ('waitlist_wave'), read by _shared.waitlist_wave()."""
    admin = require_admin(request)
    raw = next_wave_at.strip()
    if not raw:
        wiring.poll_state.set_kv("waitlist_wave", {})
        log.info("admin %s cleared the waitlist wave", admin["email"])
        return _redirect("Cleared the next-wave countdown.")
    # <input type=datetime-local> yields "YYYY-MM-DDTHH:MM" (wall-clock, no
    # tz). We treat it as UTC and normalize to an ISO instant with a trailing
    # 'Z' so the client countdown parses one unambiguous epoch for every
    # viewer regardless of their browser timezone.
    iso = raw if raw.endswith("Z") else raw + (":00Z" if len(raw) == 16 else "Z")
    try:
        datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except ValueError:
        return _redirect("Couldn't read that date/time.", "error")
    try:
        spots_val = int(spots) if spots.strip() else None
    except ValueError:
        spots_val = None
    wiring.poll_state.set_kv("waitlist_wave", {
        "next_wave_at": iso, "spots": spots_val, "note": note.strip()})
    log.info("admin %s set the waitlist wave to %s", admin["email"], iso)
    return _redirect(f"Next invite wave set for {iso}.")


@router.post("/admin/beta")
def admin_beta(request: Request, active: str = Form(""), ends_at: str = Form(""),
               note: str = Form("")):
    """Turn beta mode on/off and set (or clear) its end date. While on, every
    user is comped onto Premium (get_entitlement._resolve) and the landing +
    pricing pages show a 'free during beta' banner/countdown. Stored as the
    poll_state KV 'beta_mode'; read live by wiring._beta_active and
    _shared.beta_mode. Invalidates the whole entitlement cache so the change
    lands at once."""
    admin = require_admin(request)
    is_on = active.strip() in ("1", "on", "true", "yes")
    raw = ends_at.strip()
    iso = ""
    if raw:
        # <input type=datetime-local> -> "YYYY-MM-DDTHH:MM" wall-clock; treat as
        # UTC and normalize to an ISO instant with trailing 'Z' (same as the
        # waitlist wave), so the client countdown parses one epoch for everyone.
        iso = raw if raw.endswith("Z") else raw + (":00Z" if len(raw) == 16 else "Z")
        try:
            datetime.fromisoformat(iso.replace("Z", "+00:00"))
        except ValueError:
            return _redirect("Couldn't read that beta end date/time.", "error")
    wiring.poll_state.set_kv("beta_mode", {
        "active": is_on, "ends_at": iso, "note": note.strip()})
    wiring.get_entitlement.invalidate_all()
    log.info("admin %s set beta_mode active=%s ends_at=%s",
             admin["email"], is_on, iso or "-")
    state = "on" if is_on else "off"
    tail = f" (ends {iso})" if (is_on and iso) else ""
    return _redirect(f"Beta mode {state}{tail}.")


@router.post("/admin/instant-access")
def admin_instant_access(request: Request, active: str = Form(""),
                         slots: str = Form("")):
    """Turn Instant Access Mode on/off. Turning on (re)sets 'remaining' from
    the slots field (blank/0 leaves whatever remaining already there — lets
    'Turn off now' then 'Turn on' resume where it left off). Consumed by
    application.SignUp via wiring._instant_access_try_consume, which
    auto-deactivates this KV at 0 remaining — no separate revert step needed
    here. Stored as the poll_state KV 'instant_access_mode'; read live by
    presentation.http._shared.instant_access_open (GET /signup's form-vs-
    waitlist choice)."""
    admin = require_admin(request)
    is_on = active.strip() in ("1", "on", "true", "yes")
    current = wiring.poll_state.get_kv("instant_access_mode") or {}
    try:
        slots_val = int(slots) if slots.strip() else None
    except ValueError:
        slots_val = None
    remaining = slots_val if slots_val is not None else current.get("remaining") or 0
    wiring.poll_state.set_kv("instant_access_mode", {
        "active": is_on and remaining > 0, "remaining": remaining})
    log.info("admin %s set instant_access_mode active=%s remaining=%s",
             admin["email"], is_on, remaining)
    state = "on" if is_on else "off"
    return _redirect(f"Instant access mode {state} ({remaining} slot"
                     f"{'s' if remaining != 1 else ''}).")


@router.post("/admin/announce")
def admin_announce(request: Request, background: BackgroundTasks,
                   title: str = Form(""), body: str = Form("")):
    """Broadcast a one-off notice (ntfy + email) to every user — the
    end-of-beta 'you'll move to Free unless you upgrade' message. Fire-and-
    forget via a process-locked runner (mirrors the poll-cycle trigger)."""
    admin = require_admin(request)
    if sunset.closing():
        default_title = "Hired Watch is shutting down"
        default_body = (
            f"The last day of the hosted service is {sunset.date_text()}. "
            "Until then everything keeps working. Please export your data "
            "from Settings before that date. Hired Watch is now open source, "
            f"so you can also run your own copy: {config.SOURCE_URL}. "
            "Thank you for trying it.")
    else:
        default_title = "Hired Watch beta is wrapping up"
        default_body = (
            "Thanks for being an early user. Beta is ending soon — your account "
            "will move to the Free plan unless you upgrade. See the plans to keep "
            "Premium features running.")
    t = title.strip() or default_title
    b = body.strip() or default_body
    background.add_task(_guarded_announce, t, b)
    log.info("admin %s kicked off an all-users announcement", admin["email"])
    return _redirect("Announcement queued to all users…")
