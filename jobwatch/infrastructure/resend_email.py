"""Transactional email via Resend (one HTTP call; no SDK needed)."""
import html
import logging

import requests

from ..container import config

log = logging.getLogger("jobwatch.emails")

RESEND_API_KEY = config.RESEND_API_KEY
EMAIL_FROM = config.EMAIL_FROM
APP_BASE_URL = config.APP_BASE_URL
EMAIL_DEBUG = config.EMAIL_DEBUG


def _shell(heading: str, body_html: str, preheader: str = "") -> str:
    """Editorial-dark shell matching the app: ink ground, amber accent.

    Full HTML document (not a bare fragment) so Outlook/Gmail/Apple Mail
    render it consistently: `color-scheme` meta stops clients from
    force-inverting our intentional dark palette, and the outer
    `role="presentation"` table keeps the 520px column centered in
    Outlook's Word engine, which ignores `margin:auto` on a plain div.
    `preheader` is the hidden snippet shown next to the subject in inbox
    lists — each call site should pass something specific to that email.
    """
    pre = ""
    if preheader:
        pre = (f'<div style="display:none;max-height:0;overflow:hidden;'
               f'mso-hide:all;opacity:0;">{html.escape(preheader)}&#8203;</div>')
    return f"""\
<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="dark">
<meta name="supported-color-schemes" content="dark">
<title>Hired Watch</title>
</head>
<body style="margin:0;padding:0;background:#161310;">
{pre}
<div style="background:#161310;padding:40px 16px;font-family:Georgia,'Times New Roman',serif;">
  <table role="presentation" align="center" width="520" cellpadding="0" cellspacing="0" border="0" style="max-width:520px;width:100%;margin:0 auto;">
  <tr><td>
    <p style="font-size:28px;color:#ece5da;margin:0 0 28px;">Hired <em style="font-style:italic;">Watch</em><span style="color:#e8a33d;">.</span></p>
    <div style="border-top:1px solid #2c261f;padding-top:24px;">
      <h1 style="font-size:20px;font-weight:normal;color:#ece5da;margin:0 0 16px;">{heading}</h1>
      {body_html}
    </div>
    <p style="font-family:'Courier New',monospace;font-size:11px;color:#9a8f80;
              letter-spacing:0.08em;margin-top:32px;">
      HIRED WATCH · AUTOMATED MESSAGE · DO NOT REPLY</p>
  </td></tr>
  </table>
</div>
</body>
</html>"""


def _button(url: str, label: str) -> str:
    return (f'<a href="{url}" style="display:inline-block;background:#e8a33d;'
            f'color:#161310;text-decoration:none;padding:12px 24px;'
            f'font-family:\'Courier New\',monospace;font-size:13px;'
            f'letter-spacing:0.08em;margin:16px 0;">{label}</a>')


_MUTED = 'style="color:#9a8f80;font-size:14px;line-height:1.6;margin:8px 0;"'


def send_email(to: str, subject: str, html: str, text: str = "") -> bool:
    """`text` is the plain-text alternative part — sending HTML-only hurts
    spam scoring and skips screen readers, so every call site below
    provides one."""
    if not RESEND_API_KEY or not EMAIL_FROM:
        log.error("RESEND_API_KEY / EMAIL_FROM not configured — email not sent")
        return False
    payload = {"from": EMAIL_FROM, "to": [to], "subject": subject, "html": html}
    if text:
        payload["text"] = text
    try:
        r = requests.post(
            "https://api.resend.com/emails",
            headers={"Authorization": f"Bearer {RESEND_API_KEY}"},
            json=payload,
            timeout=15,
        )
        if r.status_code >= 400:
            log.error("resend %d: %s", r.status_code, r.text.strip())
            return False
        return True
    except Exception:
        log.exception("resend send failed")
        return False


def send_confirmation(email: str, raw_token: str) -> bool:
    url = f"{APP_BASE_URL}/confirm?token={raw_token}"
    if EMAIL_DEBUG:
        log.warning("EMAIL_DEBUG confirm link for %s: %s", email, url)
    body = (f'<p {_MUTED}>Confirm this address to activate your Hired Watch account. '
            f'The link is good for 24 hours.</p>'
            + _button(url, "CONFIRM EMAIL")
            + f'<p {_MUTED}>If you didn\'t sign up, ignore this message.</p>')
    text = (f"Confirm your Hired Watch account\n\n"
            f"Confirm this address to activate your account. The link is good "
            f"for 24 hours:\n{url}\n\nIf you didn't sign up, ignore this message.")
    return send_email(
        email, "Confirm your Hired Watch account",
        _shell("Confirm your email", body,
               preheader="Confirm this address to activate your account."),
        text)


def send_password_reset(email: str, raw_token: str) -> bool:
    url = f"{APP_BASE_URL}/reset?token={raw_token}"
    if EMAIL_DEBUG:
        log.warning("EMAIL_DEBUG reset link for %s: %s", email, url)
    body = (f'<p {_MUTED}>Someone asked to reset the password for this account. '
            f'The link is good for 1 hour and works once.</p>'
            + _button(url, "RESET PASSWORD")
            + f'<p {_MUTED}>If this wasn\'t you, ignore this message — '
              f'your password is unchanged.</p>')
    text = (f"Reset your Hired Watch password\n\n"
            f"Someone asked to reset the password for this account. The link "
            f"is good for 1 hour and works once:\n{url}\n\n"
            f"If this wasn't you, ignore this message — your password is unchanged.")
    return send_email(
        email, "Reset your Hired Watch password",
        _shell("Reset your password", body,
               preheader="This link is good for 1 hour and works once."),
        text)


def send_already_registered(email: str) -> bool:
    """Sent on signup with an existing email, instead of revealing the account."""
    url = f"{APP_BASE_URL}/forgot"
    body = (f'<p {_MUTED}>Someone (probably you) tried to create a Hired Watch '
            f'account with this address, but it already has one.</p>'
            f'<p {_MUTED}>If you forgot your password:</p>'
            + _button(url, "RESET PASSWORD"))
    text = (f"You already have a Hired Watch account\n\n"
            f"Someone (probably you) tried to create an account with this "
            f"address, but it already has one. Reset your password:\n{url}")
    return send_email(
        email, "You already have a Hired Watch account",
        _shell("Account already exists", body,
               preheader="This address already has a Hired Watch account."),
        text)


def send_waitlist_invite(email: str, link: str) -> bool:
    """Sent when an admin invites a waitlisted address; `link` carries the
    one-time invite token that bypasses the beta user cap."""
    if EMAIL_DEBUG:
        log.warning("EMAIL_DEBUG waitlist invite link for %s: %s", email, link)
    body = (f'<p {_MUTED}>A spot opened up in the Hired Watch beta. This invite '
            f'link is tied to this email address and works once.</p>'
            + _button(link, "CREATE YOUR ACCOUNT")
            + f'<p {_MUTED}>If you didn\'t join the waitlist, ignore this '
              f'message.</p>')
    text = (f"You're off the waitlist\n\n"
            f"A spot opened up in the Hired Watch beta. This invite link is "
            f"tied to this email address and works once:\n{link}\n\n"
            f"If you didn't join the waitlist, ignore this message.")
    return send_email(
        email, "Your Hired Watch invite is here",
        _shell("You're off the waitlist", body,
               preheader="A spot opened up in the beta — your invite link is inside."),
        text)


def _render_waitlist_nudge(link: str) -> tuple[str, str, str]:
    """(subject, html, text) for send_waitlist_nudge/preview_waitlist_nudge —
    split out so the /admin panel can render the exact email without a
    Resend call (preview_waitlist_nudge below)."""
    body = (f'<p {_MUTED}>Your Hired Watch invite is still waiting — it looks '
            f'like you haven\'t finished creating your account yet. This is a '
            f'fresh link tied to this email address, and it works once.</p>'
            + _button(link, "CREATE YOUR ACCOUNT")
            + f'<p {_MUTED}>If you\'re no longer interested, no action needed '
              f'— we won\'t send another reminder.</p>')
    text = (f"Your invite is still waiting\n\n"
            f"It looks like you haven't finished creating your Hired Watch "
            f"account yet. This is a fresh link tied to this email address, "
            f"and it works once:\n{link}\n\n"
            f"If you're no longer interested, no action needed — we won't "
            f"send another reminder.")
    return ("Your Hired Watch invite is still waiting",
            _shell("Still want in?", body,
                   preheader="Your beta invite hasn't been used yet — here's a fresh link."),
            text)


def send_waitlist_nudge(email: str, link: str) -> bool:
    """Reminder for an invited address that never signed up
    (application/send_engagement_nudges.py). `link` carries a freshly
    rotated token — distinct copy from send_waitlist_invite so it reads as
    a follow-up, not a duplicate of the original invite."""
    if EMAIL_DEBUG:
        log.warning("EMAIL_DEBUG waitlist nudge link for %s: %s", email, link)
    subject, html, text = _render_waitlist_nudge(link)
    return send_email(email, subject, html, text)


def preview_waitlist_nudge(email: str, link: str) -> tuple[str, str, str]:
    """Render-only twin of send_waitlist_nudge — never calls Resend. `email`
    is accepted (matching the EmailSender Protocol shape) but unused; nothing
    in the template is recipient-specific beyond `link`."""
    return _render_waitlist_nudge(link)


def send_digest(email: str, display_name: str, jobs: list[dict],
                dashboard_url: str) -> bool:
    """Daily digest of new job matches (application/send_daily_digests.py).
    `jobs` rows carry title/company/location/url/score; never called empty."""
    n = len(jobs)
    if EMAIL_DEBUG:
        log.warning("EMAIL_DEBUG digest for %s: %d jobs", email, n)
    cell = ('style="padding:8px 10px 8px 0;color:#9a8f80;font-size:13px;'
            'vertical-align:top;border-bottom:1px solid #2c261f;"')
    head_cell = ('style="padding:0 10px 8px 0;color:#9a8f80;font-family:'
                 '\'Courier New\',monospace;font-size:10px;letter-spacing:'
                 '0.08em;text-align:left;border-bottom:1px solid #2c261f;"')
    header = (f'<tr><th {head_cell}>FIT</th><th {head_cell}>ROLE</th>'
              f'<th {head_cell}>COMPANY</th><th {head_cell}>LOCATION</th></tr>')
    rows = []
    for job in jobs:
        title = html.escape(job.get("title") or "(untitled)")
        url = html.escape(job.get("url") or dashboard_url, quote=True)
        company = html.escape(job.get("company") or "")
        location = html.escape(job.get("location") or "")
        score = job.get("score")
        fit = f"{int(score)}%" if score is not None else "—"
        rows.append(
            f'<tr>'
            f'<td {cell}><span style="color:#e8a33d;font-family:\'Courier New\','
            f'monospace;">{fit}</span></td>'
            f'<td {cell}><a href="{url}" style="color:#ece5da;">{title}</a></td>'
            f'<td {cell}>{company}</td>'
            f'<td {cell}>{location}</td>'
            f'</tr>')
    who = html.escape(display_name or "there")
    noun = "match" if n == 1 else "matches"
    body = (f'<p {_MUTED}>Hi {who} — {n} new {noun} above your notify '
            f'threshold since the last digest.</p>'
            f'<table role="presentation" style="border-collapse:collapse;'
            f'width:100%;margin:12px 0;">{header}{"".join(rows)}</table>'
            + _button(dashboard_url, "OPEN DASHBOARD")
            + f'<p {_MUTED}>You can switch this digest off (or force it on) '
              f'in Settings &rarr; Notifications.</p>')
    text_rows = "\n".join(
        f"- {int(j['score'])}% {j.get('title') or '(untitled)'} "
        f"— {j.get('company') or ''} ({j.get('location') or ''})"
        if j.get("score") is not None else
        f"- {j.get('title') or '(untitled)'} — {j.get('company') or ''} "
        f"({j.get('location') or ''})"
        for j in jobs)
    text = (f"{n} new {noun}\n\nHi {display_name or 'there'} — {n} new {noun} "
            f"above your notify threshold since the last digest.\n\n{text_rows}"
            f"\n\nOpen dashboard: {dashboard_url}\n\n"
            f"Switch this digest off (or force it on) in Settings > Notifications.")
    return send_email(
        email, f"Hired Watch: {n} new {noun}",
        _shell(f"{n} new {noun}", body,
               preheader=f"{n} new {noun} above your notify threshold."),
        text)


def _render_announcement(display_name: str, subject: str, heading: str,
                         paragraphs: list[str], cta_label: str = "",
                         cta_url: str = "") -> tuple[str, str, str]:
    """(subject, html, text) for send_announcement/preview_announcement —
    split out so the /admin panel can render an onboarding-nudge preview
    without a Resend call (preview_announcement below)."""
    who = html.escape(display_name or "there")
    body = f'<p {_MUTED}>Hi {who},</p>'
    body += "".join(f'<p {_MUTED}>{html.escape(p)}</p>' for p in paragraphs)
    if cta_label and cta_url:
        body += _button(cta_url, cta_label)
    text = (f"{heading}\n\nHi {display_name or 'there'},\n\n"
            + "\n\n".join(paragraphs))
    if cta_label and cta_url:
        text += f"\n\n{cta_label}: {cta_url}"
    preheader = paragraphs[0][:140] if paragraphs else heading
    return subject, _shell(heading, body, preheader=preheader), text


def send_announcement(email: str, display_name: str, subject: str,
                      heading: str, paragraphs: list[str],
                      cta_label: str = "", cta_url: str = "") -> bool:
    """A one-off product announcement (e.g. the end-of-beta notice, or the
    onboarding-stall nudge in send_engagement_nudges.py). `paragraphs` are
    plain text (escaped here); an optional CTA button links to cta_url."""
    subj, rendered_html, text = _render_announcement(
        display_name, subject, heading, paragraphs, cta_label, cta_url)
    return send_email(email, subj, rendered_html, text)


def preview_announcement(display_name: str, subject: str, heading: str,
                         paragraphs: list[str], cta_label: str = "",
                         cta_url: str = "") -> tuple[str, str, str]:
    """Render-only twin of send_announcement — never calls Resend."""
    return _render_announcement(display_name, subject, heading, paragraphs,
                                cta_label, cta_url)


def send_weekly_signups(admin_email: str, new_users: list[dict],
                        new_waitlist: list[dict], new_feedback: list[dict],
                        dashboard_url: str) -> bool:
    """Weekly summary to one operator address of new signups and feedback
    (application/send_weekly_signup_digest.py). `new_users` rows carry at
    least email/display_name/created_at; `new_waitlist` rows carry
    email/created_at; `new_feedback` rows carry
    message/email/user_id/page_path/created_at."""
    nu, nw, nf = len(new_users), len(new_waitlist), len(new_feedback)
    if EMAIL_DEBUG:
        log.warning("EMAIL_DEBUG weekly signups for %s: %d users, %d waitlist, %d feedback",
                    admin_email, nu, nw, nf)
    cell = ('style="padding:8px 10px 8px 0;color:#9a8f80;font-size:13px;'
            'vertical-align:top;border-bottom:1px solid #2c261f;"')
    head_cell = ('style="padding:0 10px 8px 0;color:#9a8f80;font-family:'
                 '\'Courier New\',monospace;font-size:10px;letter-spacing:'
                 '0.08em;text-align:left;border-bottom:1px solid #2c261f;"')

    def _table(heading: str, rows: list[dict], name_key: str | None) -> str:
        if not rows:
            return ""
        cols = ["EMAIL", "CREATED"] if not name_key else ["NAME", "EMAIL", "CREATED"]
        header = "".join(f'<th {head_cell}>{c}</th>' for c in cols)
        body_rows = []
        for r in rows:
            cells = []
            if name_key:
                cells.append(html.escape(r.get(name_key) or ""))
            cells.append(html.escape(r.get("email") or ""))
            cells.append(html.escape(r.get("created_at") or ""))
            body_rows.append(
                "<tr>" + "".join(f'<td {cell}>{c}</td>' for c in cells) + "</tr>")
        return (f'<p {_MUTED}>{html.escape(heading)}</p>'
                f'<table role="presentation" style="border-collapse:collapse;'
                f'width:100%;margin:8px 0 20px;"><tr>{header}</tr>'
                f'{"".join(body_rows)}</table>')

    def _feedback_table(rows: list[dict]) -> str:
        if not rows:
            return ""
        header = "".join(f'<th {head_cell}>{c}</th>'
                         for c in ("MESSAGE", "FROM", "PAGE", "CREATED"))
        body_rows = []
        for r in rows:
            who = r.get("email") or (f'user {r["user_id"]}' if r.get("user_id") else "anon")
            body_rows.append(
                f'<tr><td {cell}>{html.escape(r.get("message") or "")}</td>'
                f'<td {cell}>{html.escape(who)}</td>'
                f'<td {cell}>{html.escape(r.get("page_path") or "")}</td>'
                f'<td {cell}>{html.escape(r.get("created_at") or "")}</td></tr>')
        return (f'<p {_MUTED}>{len(rows)} new feedback submission(s)</p>'
                f'<table role="presentation" style="border-collapse:collapse;'
                f'width:100%;margin:8px 0 20px;"><tr>{header}</tr>'
                f'{"".join(body_rows)}</table>')

    body = (f'<p {_MUTED}>{nu} new account(s), {nw} new waitlist signup(s), '
            f'and {nf} feedback submission(s) in the last 7 days.</p>'
            + _table(f"{nu} new user(s)", new_users, "display_name")
            + _table(f"{nw} new waitlist signup(s)", new_waitlist, None)
            + _feedback_table(new_feedback)
            + _button(dashboard_url, "OPEN ADMIN"))

    def _text_rows(rows: list[dict], name_key: str | None) -> str:
        return "\n".join(
            f"- {(r.get(name_key) + ' ') if name_key and r.get(name_key) else ''}"
            f"{r.get('email') or ''} ({r.get('created_at') or ''})"
            for r in rows)

    def _feedback_text_rows(rows: list[dict]) -> str:
        lines = []
        for r in rows:
            who = r.get("email") or (f'user {r["user_id"]}' if r.get("user_id") else "anon")
            lines.append(f'- {r.get("message") or ""} '
                         f'({who}, {r.get("page_path") or ""}, {r.get("created_at") or ""})')
        return "\n".join(lines)

    text = (f"{nu} new users, {nw} new waitlist signups, {nf} feedback this week\n\n"
            + (f"New users:\n{_text_rows(new_users, 'display_name')}\n\n" if new_users else "")
            + (f"New waitlist:\n{_text_rows(new_waitlist, None)}\n\n" if new_waitlist else "")
            + (f"New feedback:\n{_feedback_text_rows(new_feedback)}\n\n" if new_feedback else "")
            + f"Open admin: {dashboard_url}")
    return send_email(
        admin_email,
        f"Hired Watch: {nu} new users, {nw} new waitlist, {nf} feedback this week",
        _shell(f"{nu} new users, {nw} new waitlist, {nf} feedback", body,
               preheader=f"{nu} new accounts, {nw} waitlist joins, {nf} feedback this week."),
        text)


class ResendEmailSender:
    """Adapter implementing domain.gateways.EmailSender by delegating to the
    module-level functions above."""

    def send_confirmation(self, email: str, raw_token: str) -> bool:
        return send_confirmation(email, raw_token)

    def send_password_reset(self, email: str, raw_token: str) -> bool:
        return send_password_reset(email, raw_token)

    def send_already_registered(self, email: str) -> bool:
        return send_already_registered(email)

    def send_waitlist_invite(self, email: str, link: str) -> bool:
        return send_waitlist_invite(email, link)

    def send_waitlist_nudge(self, email: str, link: str) -> bool:
        return send_waitlist_nudge(email, link)

    def preview_waitlist_nudge(self, email: str, link: str) -> tuple[str, str, str]:
        return preview_waitlist_nudge(email, link)

    def send_digest(self, email: str, display_name: str, jobs: list[dict],
                    dashboard_url: str) -> bool:
        return send_digest(email, display_name, jobs, dashboard_url)

    def send_announcement(self, email: str, display_name: str, subject: str,
                          heading: str, paragraphs: list[str],
                          cta_label: str = "", cta_url: str = "") -> bool:
        return send_announcement(email, display_name, subject, heading,
                                 paragraphs, cta_label, cta_url)

    def preview_announcement(self, display_name: str, subject: str,
                             heading: str, paragraphs: list[str],
                             cta_label: str = "", cta_url: str = "") -> tuple[str, str, str]:
        return preview_announcement(display_name, subject, heading,
                                    paragraphs, cta_label, cta_url)

    def send_weekly_signups(self, admin_email: str, new_users: list[dict],
                            new_waitlist: list[dict], new_feedback: list[dict],
                            dashboard_url: str) -> bool:
        return send_weekly_signups(admin_email, new_users, new_waitlist,
                                   new_feedback, dashboard_url)
