"""Admin panel: one server-rendered page, three tables (users, waitlist,
feedback).
House style — hairline rules, mono small-caps labels, no framework, no
pagination (see the plan's "no pagination at 100 users"). Every mutating
action is a plain HTML form POST that redirects back to /admin with a
flash message in the query string; confirm() guards the destructive ones
(disable, delete) — no other JS needed.
"""
from datetime import datetime, timedelta, timezone
from string import Template
from urllib.parse import quote

from ... import application
from ...application import UserRow
from ...container import sunset
from ...domain import poll_skip
from ...domain.entities import FeedbackEntry, WaitlistEntry
from .templates import NAV_CSS, esc, flash, nav, page

ADMIN_CSS = NAV_CSS + """
.admin-wrap{max-width:1200px;margin:0 auto;padding:26px 24px 90px}
.admin-wrap h1{font-size:26px;margin:0 0 4px}
.admin-wrap h2{font-size:19px;margin:36px 0 4px}
.admin-wrap .lede{color:var(--muted);margin:0 0 20px;max-width:70ch}
table.admin{width:100%;border-collapse:collapse;font-size:13px;margin-top:12px}
table.admin th{text-align:left;font-family:var(--mono);font-size:10.5px;
  letter-spacing:.1em;text-transform:uppercase;color:var(--faint);
  padding:8px 10px;border-bottom:1px solid var(--rule-strong);white-space:nowrap}
table.admin td{padding:9px 10px;border-bottom:1px solid var(--rule);
  vertical-align:top}
table.admin tr:hover td{background:rgba(232,163,61,.03)}
table.admin .mono{font-family:var(--mono);font-size:11.5px;color:var(--muted)}
table.admin .you{color:var(--faint);font-family:var(--mono);font-size:11px}
.pill{display:inline-block;font-family:var(--mono);font-size:10px;
  letter-spacing:.08em;text-transform:uppercase;padding:2px 7px;
  border:1px solid var(--rule-strong);color:var(--muted)}
.pill.on{color:var(--ok);border-color:var(--ok)}
.pill.off{color:var(--danger);border-color:var(--danger)}
.pill.admin{color:var(--acc);border-color:var(--acc-dim)}
.actions{display:flex;gap:6px;flex-wrap:wrap}
.actions form{margin:0}
.actions button{font-family:var(--mono);font-size:10px;letter-spacing:.06em;
  text-transform:uppercase;padding:5px 9px;border:1px solid var(--rule-strong);
  background:transparent;color:var(--muted);cursor:pointer}
.actions button:hover{border-color:var(--acc);color:var(--acc)}
.actions button.danger:hover{border-color:var(--danger);color:var(--danger)}
.actions.small{margin-top:4px}
/* the Onboarding/Nudge columns' Preview link, styled to match .actions button */
.btnlink{font-family:var(--mono);font-size:10px;letter-spacing:.06em;
  text-transform:uppercase;padding:5px 9px;border:1px solid var(--rule-strong);
  color:var(--muted);text-decoration:none;display:inline-block}
.btnlink:hover{border-color:var(--acc);color:var(--acc)}
.wl-form{display:flex;gap:10px;align-items:center;margin:14px 0}
.wl-form input[type=email]{max-width:280px}
/* --- per-user monthly evaluate-cap override --- */
.cap-form{display:flex;gap:5px;align-items:center;margin:0}
.cap-form input[type=number]{background:transparent;border:none;
  border-bottom:1px solid var(--rule-strong);color:var(--text);
  padding:4px 2px;font:inherit;border-radius:0;color-scheme:dark;width:66px}
.cap-form input:focus{outline:none;border-bottom-color:var(--acc)}
.cap-form button{font-family:var(--mono);font-size:10px;letter-spacing:.06em;
  text-transform:uppercase;padding:4px 7px;border:1px solid var(--rule-strong);
  background:transparent;color:var(--muted);cursor:pointer}
.cap-form button:hover{border-color:var(--acc);color:var(--acc)}
/* --- beta mode + announce --- */
.beta-state{font-family:var(--mono);font-size:11px}
.beta-state.on{color:var(--ok)}
.beta-state.off{color:var(--faint)}
.announce-form textarea{background:transparent;border:1px solid var(--rule-strong);
  color:var(--text);padding:8px;font:inherit;width:100%;max-width:560px;
  border-radius:0;min-height:64px;color-scheme:dark}
.announce-form textarea:focus{outline:none;border-color:var(--acc)}
/* --- next-invite-wave setter --- */
.wave-form{flex-wrap:wrap;align-items:flex-end}
.wave-form label{display:flex;flex-direction:column;gap:5px;margin:0;
  font-family:var(--mono);font-size:10.5px;letter-spacing:.1em;
  text-transform:uppercase;color:var(--faint)}
.wave-form input[type=datetime-local],.wave-form input[type=number],
.wave-form input[type=text]{background:transparent;border:none;
  border-bottom:1px solid var(--rule-strong);color:var(--text);
  padding:7px 2px;font:inherit;border-radius:0;color-scheme:dark}
.wave-form input:focus{outline:none;border-bottom-color:var(--acc)}
.wave-clear{display:inline;margin:0 0 0 4px}
.run-cycle{display:inline;margin-left:12px}
.run-cycle button{font-family:var(--mono);font-size:10px;letter-spacing:.06em;
  text-transform:uppercase;padding:5px 9px;border:1px solid var(--rule-strong);
  background:transparent;color:var(--muted);cursor:pointer}
.run-cycle button:hover{border-color:var(--acc);color:var(--acc)}
/* --- per-user economics disclosure --- */
.disc{font-family:var(--mono);font-size:11px;line-height:1;width:18px;
  padding:2px 0;margin-right:7px;border:1px solid var(--rule-strong);
  background:transparent;color:var(--faint);cursor:pointer;
  transition:transform .12s ease,color .12s ease,border-color .12s ease}
.disc:hover{color:var(--acc);border-color:var(--acc)}
.disc[aria-expanded=true]{transform:rotate(90deg);color:var(--acc);
  border-color:var(--acc)}
.email-cell{display:flex;align-items:baseline}
tr.econ-row>td{padding:0;border-bottom:1px solid var(--rule)}
tr.econ-row[hidden]{display:none}
.econ-panel{padding:16px 20px 20px 38px;
  border-left:2px solid var(--acc-dim);margin:2px 0 6px;
  background:rgba(232,163,61,.02)}
.econ-grid{display:grid;grid-template-columns:repeat(2,minmax(210px,1fr));
  gap:14px 34px;max-width:760px}
.econ-block h4{font-family:var(--mono);font-size:10px;letter-spacing:.14em;
  text-transform:uppercase;color:var(--faint);margin:0 0 8px;
  padding-bottom:5px;border-bottom:1px solid var(--rule)}
table.econ{width:100%;border-collapse:collapse;
  font-variant-numeric:tabular-nums}
table.econ th{text-align:left;font-family:var(--body,inherit);
  font-weight:400;font-size:12.5px;color:var(--muted);padding:4px 0;
  border:0;text-transform:none;letter-spacing:0;white-space:nowrap}
table.econ td{font-family:var(--mono);font-size:12.5px;text-align:right;
  padding:4px 0 4px 18px;border:0;color:var(--text,inherit);
  vertical-align:baseline}
table.econ .col-h{font-size:9.5px;letter-spacing:.12em;text-transform:uppercase;
  color:var(--faint)}
table.econ tr.rule td,table.econ tr.rule th{border-top:1px solid var(--rule);
  padding-top:9px}
table.econ tr.margin th{color:var(--text,inherit);font-weight:600}
table.econ tr.margin td{font-size:14px;font-weight:600}
.econ td.pos{color:var(--ok)}
.econ td.neg{color:var(--danger)}
.econ-note{font-family:var(--mono);font-size:10.5px;color:var(--faint);
  margin:14px 0 0;max-width:70ch;line-height:1.5}
.econ-empty{font-family:var(--mono);font-size:11.5px;color:var(--faint);
  padding:2px 0}
"""

_PAGE = Template("""
$nav
<div class="admin-wrap">
  <h1>Admin</h1>
  <p class="lede">Users, plans, spend, and the waitlist. Not linked from
    anywhere — bookmark this page.</p>
  $flash

  <h2>Users <span class="mono">($count)</span>
    <form class="run-cycle" method="post" action="/admin/poll/run"
      onsubmit="return confirm('Run a full poll cycle now for all due users?')">
      <button type="submit">Run poll cycle</button></form>
  </h2>
  <table class="admin">
    <thead><tr>
      <th>Email</th><th>Name</th><th>Created</th><th>Plan</th>
      <th>Eval cap</th>
      <th>Trial ends</th><th>Status</th><th>Onboarding</th><th>Today</th><th>Poll</th>
      <th>Polls/day</th><th>Next poll</th>
      <th>Spend</th><th>Actions</th>
    </tr></thead>
    <tbody>$user_rows</tbody>
  </table>

  $onboarding_nudges_panel

  $beta_panel

  $instant_panel

  $announce_panel

  $wave_panel

  <h2>Waitlist <span class="mono">($wl_count)</span></h2>
  <form class="wl-form" method="post" action="/admin/waitlist/invite">
    <input type="email" name="email" placeholder="email to invite directly" required>
    <button class="btn small" type="submit">Invite</button>
  </form>
  <table class="admin">
    <thead><tr><th>Email</th><th>Joined</th><th>Invited</th><th>Nudge</th><th>Actions</th></tr></thead>
    <tbody>$wl_rows</tbody>
  </table>

  $waitlist_nudges_panel

  <h2>Feedback <span class="mono">($fb_count)</span></h2>
  <table class="admin">
    <thead><tr><th>Message</th><th>From</th><th>Page</th><th>Sent</th></tr></thead>
    <tbody>$fb_rows</tbody>
  </table>
</div>
<script>
function togEcon(btn){
  var row=document.getElementById(btn.getAttribute('aria-controls'));
  if(!row)return;
  var open=row.hasAttribute('hidden');
  if(open)row.removeAttribute('hidden');else row.setAttribute('hidden','');
  btn.setAttribute('aria-expanded',open?'true':'false');
}
</script>
""")


def _money(v: float) -> str:
    """$1.23 / -$1.23 — a leading minus outside the dollar sign reads as a
    negative amount, which is how an underwater margin should look."""
    return f"-${-v:,.2f}" if v < 0 else f"${v:,.2f}"


def _econ_metric_rows(s) -> str:
    """The four activity metrics (documents/jobs) as plain count rows."""
    rows = [
        ("Tailored r&eacute;sum&eacute;s", s.tailored_resumes_total, s.tailored_resumes_month),
        ("Cover letters", s.cover_letters_total, s.cover_letters_month),
        ("Evaluated jobs", s.evaluated_total, s.evaluated_month),
        ("Notified jobs", s.notified_total, s.notified_month),
    ]
    return "".join(
        f'<tr><th>{label}</th><td>{lt:,}</td><td>{mo:,}</td></tr>'
        for label, lt, mo in rows)


def _sign_class(v: float) -> str:
    return "pos" if v >= 0 else "neg"


def _econ_panel(row: UserRow) -> str:
    """The expandable economics detail for one user: lifetime vs this-month
    counts, LLM cost, revenue, and margin. `row.stats` is None whenever the
    admin list was built without the stat repos (only the /admin page wires
    them) — render nothing meaningful in that case."""
    s = row.stats
    if s is None:
        return '<div class="econ-panel"><p class="econ-empty">no stats</p></div>'
    ml, mm = s.margin_lifetime, s.margin_month
    return f"""<div class="econ-panel">
  <div class="econ-grid">
    <div class="econ-block">
      <h4>Activity</h4>
      <table class="econ">
        <thead><tr><th></th><th class="col-h">Lifetime</th>
          <th class="col-h">This month</th></tr></thead>
        <tbody>{_econ_metric_rows(s)}</tbody>
      </table>
    </div>
    <div class="econ-block">
      <h4>Economics</h4>
      <table class="econ">
        <thead><tr><th></th><th class="col-h">Lifetime</th>
          <th class="col-h">This month</th></tr></thead>
        <tbody>
          <tr><th>LLM cost</th><td>{_money(s.cost_lifetime)}</td>
            <td>{_money(s.cost_month)}</td></tr>
          <tr><th>Revenue</th><td>{_money(s.revenue_lifetime)}</td>
            <td>{_money(s.revenue_month)}</td></tr>
          <tr class="rule margin"><th>Margin</th>
            <td class="{_sign_class(ml)}">{_money(ml)}</td>
            <td class="{_sign_class(mm)}">{_money(mm)}</td></tr>
        </tbody>
      </table>
    </div>
  </div>
  <p class="econ-note">Lifetime revenue = {_money(s.revenue_month)}/mo &times;
    {s.months_active} mo active, at the current plan. LLM cost is snapshotted
    each month (OpenRouter's per-user key resets monthly), so lifetime cost
    accumulates from when snapshotting began.</p>
</div>"""


def _usage_str(counts: dict) -> str:
    return (f'tailor {counts.get("tailor", 0)} '
           f'&middot; cover {counts.get("cover", 0)} '
           f'&middot; score {counts.get("score", 0)}')


def _spend_str(spend: dict | None) -> str:
    if not spend:
        return "-"
    return f'${spend["usage"]:.2f} / ${spend["limit"]:.2f}'


def _polls_str(row: UserRow) -> str:
    return f'{row.polls_per_day}/day &middot; ~{row.interval_minutes}m'


def _next_poll_str(last_poll_at: str | None, interval_minutes: int,
                   poll_skip_until: str | None = None,
                   not_pollable_reason: str = "") -> str:
    """When this user is next due. None last_poll_at (never polled) = due now.

    A user the scheduled cycle excludes outright (no searches, unconfirmed,
    profile off, ...) is never due at all — surface the reason instead of a
    cadence, which would otherwise read "due now" forever. An active skip
    window is the same story (the cycle drops the user while it lasts), shown
    next. poll_skip_until is naive-local ISO, compared on the same naive clock
    the skip policy uses (poll_skip.py)."""
    if not_pollable_reason:
        return f'not polling &middot; {esc(not_pollable_reason)}'
    if poll_skip.is_skipped(poll_skip_until, datetime.now()):
        if poll_skip.is_paused(poll_skip_until):
            return "paused by user"
        try:
            resume = datetime.fromisoformat(poll_skip_until)
            return f'skipping &middot; resumes {resume.strftime("%m-%d %H:%M")}'
        except (ValueError, TypeError):
            return "skipping"
    if not last_poll_at:
        return "due now"
    try:
        last = datetime.fromisoformat(last_poll_at)
    except ValueError:
        return "due now"
    if last.tzinfo is None:
        last = last.replace(tzinfo=timezone.utc)
    nxt = last + timedelta(minutes=interval_minutes)
    now = datetime.now(timezone.utc)
    if nxt <= now:
        return "due now"
    mins = int((nxt - now).total_seconds() // 60)
    rel = f"in {mins}m" if mins < 60 else f"in {mins // 60}h {mins % 60}m"
    return f'{rel} &middot; {nxt.strftime("%H:%M")}Z'


def _status_pill(active: bool) -> str:
    return (f'<span class="pill {"on" if active else "off"}">'
           f'{"active" if active else "disabled"}</span>')


# Friendlier labels than the raw not_pollable_reason strings for the
# "Onboarding" column — those strings are shared with (and must keep
# matching) domain/poll_eligibility.not_pollable_reason.
_ONBOARDING_LABEL = {
    "": "pollable",
    "account disabled": "account disabled",
    "email unconfirmed": "unconfirmed",
    "no profile": "no profile",
    "polling off (profile)": "polling off",
    "no searches": "needs searches",
    "no criteria": "needs criteria",
}


def _onboarding_cell(row: UserRow) -> str:
    """Step label + nudge state/actions. Preview/Send/Mute are only offered
    for the stall reasons send_engagement_nudges.py actually nudges
    (application.ONBOARDING_STALL_REASONS) — showing them for e.g.
    "unconfirmed" would be a dead end, since no nudge would ever fire."""
    reason = row.not_pollable_reason
    label = esc(_ONBOARDING_LABEL.get(reason, reason or "pollable"))
    bits = [label]
    if row.nudge_muted:
        bits.append('<span class="pill off">muted</span>')
    elif row.nudge_sent_at:
        bits.append(f'<span class="mono">nudged {esc(row.nudge_sent_at[:10])}</span>')
    cell = " ".join(bits)
    if reason not in application.ONBOARDING_STALL_REASONS:
        return cell
    actions = (f'<a class="btnlink" href="/admin/users/{esc(row.id)}/nudge-preview" '
              f'target="_blank" rel="noopener">Preview</a>'
              f'<form method="post" action="/admin/users/{esc(row.id)}/nudge-send" '
              f'onsubmit="return confirm(\'Send the onboarding nudge to '
              f'{esc(row.email)} right now?\')">'
              f'<button type="submit">Send</button></form>')
    if row.nudge_muted:
        actions += (f'<form method="post" action="/admin/users/{esc(row.id)}/nudge-unmute">'
                   f'<button type="submit">Unmute</button></form>')
    else:
        actions += (f'<form method="post" action="/admin/users/{esc(row.id)}/nudge-mute">'
                   f'<button type="submit">Mute</button></form>')
    return f'{cell}<div class="actions small">{actions}</div>'


def _user_row(row: UserRow, acting_admin_id: str) -> str:
    is_self = row.id == acting_admin_id
    badges = _status_pill(row.is_active)
    if row.is_admin:
        badges += ' <span class="pill admin">admin</span>'
    # Run-now is safe on any account (incl. your own), unlike disable/delete.
    run_now = (f'<form method="post" action="/admin/users/{esc(row.id)}/poll">'
               f'<button type="submit">Run now</button></form>')
    if is_self:
        actions = run_now + '<span class="you">(you)</span>'
    else:
        actions = [run_now]
        if row.is_active:
            actions.append(
                f'<form method="post" action="/admin/users/{esc(row.id)}/disable">'
                f'<button type="submit">Disable</button></form>')
        else:
            actions.append(
                f'<form method="post" action="/admin/users/{esc(row.id)}/enable">'
                f'<button type="submit">Enable</button></form>')
        if row.plan != "comped":
            actions.append(
                f'<form method="post" action="/admin/users/{esc(row.id)}/comp">'
                f'<button type="submit">Comp</button></form>')
        actions.append(
            f'<form method="post" action="/admin/users/{esc(row.id)}/delete" '
            f'onsubmit="return confirm(\'Permanently delete {esc(row.email)}? '
            f'This cannot be undone.\')">'
            f'<button type="submit" class="danger">Delete</button></form>')
        actions = "".join(actions)
    econ_id = f"econ_{esc(row.id)}"
    disc = (f'<button class="disc" type="button" aria-expanded="false" '
            f'aria-controls="{econ_id}" onclick="togEcon(this)" '
            f'title="Lifetime &amp; month stats">&#9656;</button>')
    return f"""<tr>
  <td><div class="email-cell">{disc}{esc(row.email)}</div></td>
  <td>{esc(row.display_name)}</td>
  <td class="mono">{esc((row.created_at or "")[:10])}</td>
  <td class="mono">{esc(row.plan)}</td>
  <td>{_score_limit_cell(row)}</td>
  <td class="mono">{esc((row.trial_ends_at or "-")[:10] if row.trial_ends_at else "-")}</td>
  <td>{badges}</td>
  <td>{_onboarding_cell(row)}</td>
  <td class="mono">{_usage_str(row.usage_today)}</td>
  <td class="mono">{esc(row.poll_status)}</td>
  <td class="mono">{_polls_str(row)}</td>
  <td class="mono">{_next_poll_str(row.last_poll_at, row.interval_minutes, row.poll_skip_until, row.not_pollable_reason)}</td>
  <td class="mono">{_spend_str(row.spend)}</td>
  <td><div class="actions">{actions}</div></td>
</tr>
<tr class="econ-row" id="{econ_id}" hidden>
  <td colspan="14">{_econ_panel(row)}</td>
</tr>"""


def _waitlist_nudge_cell(entry: WaitlistEntry, nudge: dict | None) -> str:
    """Nudge state + Preview/Mute actions — only meaningful once invited
    (uninvited entries have no nudge to fire; see
    send_engagement_nudges.py's "never invited — nothing to nudge" skip)."""
    if not entry.invited_at:
        return '<span class="mono">-</span>'
    nudge = nudge or {}
    bits = []
    if nudge.get("muted"):
        bits.append('<span class="pill off">muted</span>')
    elif nudge.get("sent_at"):
        bits.append(f'<span class="mono">nudged {esc(nudge["sent_at"][:10])}</span>')
    else:
        bits.append('<span class="mono">not yet</span>')
    email_q = quote(entry.email)
    actions = (f'<a class="btnlink" href="/admin/waitlist/nudge-preview?email={email_q}" '
              f'target="_blank" rel="noopener">Preview</a>'
              f'<form method="post" action="/admin/waitlist/nudge-send" '
              f'onsubmit="return confirm(\'Send the waitlist nudge to '
              f'{esc(entry.email)} right now?\')">'
              f'<input type="hidden" name="email" value="{esc(entry.email)}">'
              f'<button type="submit">Send</button></form>')
    if nudge.get("muted"):
        actions += (
            f'<form method="post" action="/admin/waitlist/nudge-unmute">'
            f'<input type="hidden" name="email" value="{esc(entry.email)}">'
            f'<button type="submit">Unmute</button></form>')
    else:
        actions += (
            f'<form method="post" action="/admin/waitlist/nudge-mute">'
            f'<input type="hidden" name="email" value="{esc(entry.email)}">'
            f'<button type="submit">Mute</button></form>')
    return " ".join(bits) + f'<div class="actions small">{actions}</div>'


def _waitlist_row(entry: WaitlistEntry, nudge: dict | None = None) -> str:
    invited = esc((entry.invited_at or "")[:16].replace("T", " ")) or "-"
    if entry.invited_at:
        action = (
            f'<form method="post" action="/admin/waitlist/invite">'
            f'<input type="hidden" name="email" value="{esc(entry.email)}">'
            f'<button type="submit">Re-invite</button></form>')
    else:
        action = (
            f'<form method="post" action="/admin/waitlist/invite">'
            f'<input type="hidden" name="email" value="{esc(entry.email)}">'
            f'<button type="submit">Invite</button></form>')
    action += (
        f'<form method="post" action="/admin/waitlist/remove">'
        f'<input type="hidden" name="email" value="{esc(entry.email)}">'
        f'<button type="submit" class="danger">Remove</button></form>')
    return f"""<tr>
  <td>{esc(entry.email)}</td>
  <td class="mono">{esc((entry.created_at or "")[:16].replace("T", " "))}</td>
  <td class="mono">{invited}</td>
  <td>{_waitlist_nudge_cell(entry, nudge)}</td>
  <td><div class="actions">{action}</div></td>
</tr>"""


def _feedback_row(entry: FeedbackEntry) -> str:
    who = entry.email or (f"user {entry.user_id}" if entry.user_id else "anonymous")
    return f"""<tr>
  <td>{esc(entry.message)}</td>
  <td class="mono">{esc(who)}</td>
  <td class="mono">{esc(entry.page_path or "-")}</td>
  <td class="mono">{esc((entry.created_at or "")[:16].replace("T", " "))}</td>
</tr>"""


def _score_limit_cell(row: UserRow) -> str:
    """Inline setter for this user's monthly evaluate-cap override. Empty field
    = tier default (placeholder shows 'default'); a number overrides it.
    Clearing (submit empty) resets to the default. See
    application/set_score_limit.py + POST /admin/users/{id}/score-limit."""
    val = esc(row.score_month_override) if row.score_month_override is not None else ""
    return (f'<form class="cap-form" method="post" '
            f'action="/admin/users/{esc(row.id)}/score-limit">'
            f'<input type="number" name="limit" min="0" value="{val}" '
            f'placeholder="default">'
            f'<button type="submit">Set</button></form>')


def _beta_panel(beta: dict) -> str:
    """Beta-mode toggle + optional end date. While on, every user is comped
    onto Premium and the landing/pricing pages show a 'free during beta'
    banner/countdown. Writes the poll_state 'beta_mode' KV (POST /admin/beta)."""
    beta = beta or {}
    is_on = bool(beta.get("active"))
    ends = beta.get("ends_at") or ""
    state = ('<span class="beta-state on">ON</span>' if is_on
             else '<span class="beta-state off">off</span>')
    when = f' &middot; ends <strong>{esc(ends)}</strong>' if (is_on and ends) else ""
    dt_val = esc(ends[:16]) if ends else ""
    # Flip target: the single submit button toggles to the opposite state.
    next_active = "0" if is_on else "1"
    btn = "Turn beta off" if is_on else "Turn beta on"
    return f"""
  <h2>Beta mode</h2>
  <p class="lede">Currently {state}{when}. While on, every account is comped
    onto Premium and the landing &amp; pricing pages show a &ldquo;free during
    beta&rdquo; banner (with a countdown when an end date is set). When the end
    date passes, users fall back to their real tier automatically.</p>
  <form class="wl-form wave-form" method="post" action="/admin/beta">
    <input type="hidden" name="active" value="{next_active}">
    <label>End date (UTC, optional)
      <input type="datetime-local" name="ends_at" value="{dt_val}"></label>
    <button class="btn small primary" type="submit">{btn}</button>
  </form>"""


def _instant_panel(instant: dict) -> str:
    """Instant Access Mode: while on with slots remaining, the next N
    waitlist/beta-cap-gated signups skip the invite-token requirement
    entirely and are signed straight in on an unconfirmed account (dashboard
    access right away, with an unverified-email banner) instead of waiting on
    an admin-sent invite. Writes the poll_state 'instant_access_mode' KV
    (POST /admin/instant-access); consumed by application.SignUp via
    wiring._instant_access_try_consume, which auto-turns this off at 0
    remaining."""
    instant = instant or {}
    is_on = bool(instant.get("active"))
    remaining = instant.get("remaining") or 0
    state = (f'<span class="beta-state on">ON</span> &middot; '
             f'<strong>{remaining}</strong> slot{"" if remaining == 1 else "s"} left'
             if is_on else '<span class="beta-state off">off</span>')
    # Flip target: the single submit button toggles to the opposite state.
    # Turning on (re)sets remaining from the slots field; turning off leaves
    # remaining untouched so a later "Turn on" with a blank slots field just
    # resumes wherever it left off.
    next_active = "0" if is_on else "1"
    btn = "Turn off now" if is_on else "Turn on"
    return f"""
  <h2>Instant access mode</h2>
  <p class="lede">Currently {state}. While on, the next signups that would
    otherwise hit the waitlist/invite gate get an account and a session
    right away instead &mdash; dashboard access immediately, with an
    &ldquo;unverified email&rdquo; banner until they click the confirm link
    in their signup email. Turns itself off automatically once the slots run
    out.</p>
  <form class="wl-form wave-form" method="post" action="/admin/instant-access">
    <input type="hidden" name="active" value="{next_active}">
    <label>Slots to grant
      <input type="number" name="slots" min="0" placeholder="e.g. 10"
        style="max-width:80px"></label>
    <button class="btn small primary" type="submit">{btn}</button>
  </form>"""


def _announce_panel() -> str:
    """Broadcast a one-off notice to every user (ntfy + email) — the
    end-of-beta 'you'll move to Free unless you upgrade' message. POST
    /admin/announce; blank fields fall back to a sensible default."""
    if sunset.closing():
        blurb = ("Leave blank to send the default shutdown notice. The email "
                 "includes an &ldquo;Export your data&rdquo; button linking to "
                 "Settings.")
    else:
        blurb = ("Leave blank to send the default beta-ending notice. The email "
                 "includes a &ldquo;See plans&rdquo; button linking to /pricing.")
    return f"""
  <h2>Announce to all users</h2>
  <p class="lede">Send a one-off push + email to every account. {blurb}</p>
  <form class="wl-form announce-form" method="post" action="/admin/announce"
    style="flex-direction:column;align-items:flex-start;gap:8px"
    onsubmit="return confirm('Send this to ALL users right now?')">
    <input type="text" name="title" placeholder="Title (optional)"
      style="max-width:560px;width:100%">
    <textarea name="body" placeholder="Message (optional)"></textarea>
    <button class="btn small primary" type="submit">Send to all users</button>
  </form>"""


def _wave_panel(wave: dict) -> str:
    """The 'Next invite wave' setter: a small UTC datetime + spots + note form
    writing the poll_state 'waitlist_wave' KV row (POST /admin/waitlist/wave).
    Shows the current setting, or that it's cleared (evergreen waitlist copy)."""
    wave = wave or {}
    nxt = wave.get("next_wave_at") or ""
    spots = wave.get("spots")
    note = wave.get("note") or ""
    if nxt:
        bits = [f'next wave <strong>{esc(nxt)}</strong>']
        if spots:
            bits.append(f'{esc(spots)} spots')
        if note:
            bits.append(esc(note))
        current = " &middot; ".join(bits)
        clear = ('<form class="wave-clear" method="post" '
                 'action="/admin/waitlist/wave">'
                 '<button class="btn small" type="submit">Clear</button></form>')
    else:
        current = ("not set &mdash; the waitlist page and hero show evergreen "
                   "copy with no timer")
        clear = ""
    dt_val = esc(nxt[:16]) if nxt else ""
    spots_val = esc(spots) if spots else ""
    return f"""
  <h2>Next invite wave</h2>
  <p class="lede">Set a target date/time (UTC) for the next batch of invites &mdash;
    a live countdown then shows on the waitlist page and the landing hero.
    Save with an empty date to clear it. Current: {current}.</p>
  <form class="wl-form wave-form" method="post" action="/admin/waitlist/wave">
    <label>When (UTC)
      <input type="datetime-local" name="next_wave_at" value="{dt_val}"></label>
    <label>Spots
      <input type="number" name="spots" min="0" value="{spots_val}"
        placeholder="opt" style="max-width:80px"></label>
    <label>Note
      <input type="text" name="note" value="{esc(note)}"
        placeholder="optional line" style="max-width:220px"></label>
    <button class="btn small primary" type="submit">Save</button>
    {clear}
  </form>"""


def _auto_send_state(hour_utc: int) -> str:
    if hour_utc >= 0:
        return f'<span class="beta-state on">ON</span> &middot; daily at {hour_utc:02d}:00 UTC'
    return '<span class="beta-state off">off</span> &mdash; manual only'


def _onboarding_nudges_panel(hour_utc: int) -> str:
    """Manual trigger for JUST the onboarding half of the engagement-nudge
    sweep (POST /admin/nudges/run-onboarding) — kept separate from the
    waitlist panel below the Waitlist table so each audience is a distinct,
    clearly-labeled action rather than one button covering both. During
    beta ENGAGEMENT_NUDGE_HOUR_UTC defaults to -1 (auto-cron off), so
    nothing goes out to a real user without this click (or the per-row
    Send button in the Onboarding column above)."""
    return f"""
  <h2>Onboarding nudges</h2>
  <p class="lede">Automatic daily send: {_auto_send_state(hour_utc)}. Reminds
    signed-up-but-stalled users (see the Onboarding column above) to finish
    setting criteria/searches. Muted or already-nudged users are skipped;
    use a row's own Send button in the Onboarding column to nudge just one
    person instead of everyone due.</p>
  <form class="wl-form" method="post" action="/admin/nudges/run-onboarding"
    onsubmit="return confirm('Send onboarding nudges now to every due, unmuted user?')">
    <button class="btn small primary" type="submit">Send onboarding nudges now</button>
  </form>"""


def _waitlist_nudges_panel(hour_utc: int) -> str:
    """Manual trigger for JUST the waitlist half of the sweep (POST
    /admin/nudges/run-waitlist) — see _onboarding_nudges_panel's docstring."""
    return f"""
  <h2>Waitlist nudges</h2>
  <p class="lede">Automatic daily send: {_auto_send_state(hour_utc)}. Reminds
    invited-but-not-signed-up addresses (see the Nudge column below). Muted
    or already-nudged addresses are skipped; use a row's own Send button
    below to nudge just one address instead of everyone due.</p>
  <form class="wl-form" method="post" action="/admin/nudges/run-waitlist"
    onsubmit="return confirm('Send waitlist nudges now to every due, unmuted invite?')">
    <button class="btn small primary" type="submit">Send waitlist nudges now</button>
  </form>"""


def render_admin(user: dict, rows: list[UserRow], waitlist: list[WaitlistEntry],
                 wave: dict | None = None,
                 flash_msg: str = "", flash_kind: str = "",
                 beta: dict | None = None,
                 feedback: list[FeedbackEntry] | None = None,
                 wl_nudges: dict | None = None,
                 nudge_hour_utc: int = -1,
                 instant: dict | None = None) -> str:
    feedback = feedback or []
    # {email: {"sent_at": str|None, "muted": bool}} for invited waitlist
    # entries — see admin_routes.admin_page's docstring for why this is
    # computed at the route rather than a use case.
    wl_nudges = wl_nudges or {}
    body = _PAGE.safe_substitute(
        nav=nav(user, ""),
        flash=flash(flash_msg, flash_kind),
        count=len(rows),
        user_rows="".join(_user_row(r, user["id"]) for r in rows)
                  or '<tr><td colspan="14" class="mono">no users</td></tr>',
        beta_panel=_beta_panel(beta),
        instant_panel=_instant_panel(instant),
        announce_panel=_announce_panel(),
        wave_panel=_wave_panel(wave),
        onboarding_nudges_panel=_onboarding_nudges_panel(nudge_hour_utc),
        waitlist_nudges_panel=_waitlist_nudges_panel(nudge_hour_utc),
        wl_count=len(waitlist),
        wl_rows="".join(_waitlist_row(e, wl_nudges.get(e.email)) for e in waitlist)
               or '<tr><td colspan="5" class="mono">empty</td></tr>',
        fb_count=len(feedback),
        fb_rows="".join(_feedback_row(e) for e in feedback)
               or '<tr><td colspan="4" class="mono">empty</td></tr>',
    )
    return page("Admin", body, ADMIN_CSS)
