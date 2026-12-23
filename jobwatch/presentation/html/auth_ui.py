"""Auth pages: login, signup, confirm, forgot, reset. Centered narrow column,
oversized italic masthead, underline inputs, staggered reveal."""
from .templates import (COUNTDOWN_CSS, COUNTDOWN_JS, countdown, esc, flash,
                        masthead, page)

AUTH_CSS = """
.auth-wrap{min-height:100vh;display:flex;align-items:center;justify-content:center;padding:32px 20px}
.auth-col{width:100%;max-width:400px}
.auth-col .masthead{font-size:52px;display:block;margin-bottom:6px}
.auth-sub{font-family:var(--mono);font-size:11px;letter-spacing:.22em;
  text-transform:uppercase;color:var(--muted);margin:0 0 44px;
  border-bottom:1px solid var(--rule);padding-bottom:20px}
.auth-col form{margin:0}
.auth-actions{margin-top:34px;display:flex;align-items:center;gap:18px}
.auth-links{margin-top:40px;padding-top:18px;border-top:1px solid var(--rule);
  display:flex;gap:22px}
.auth-links a{font-family:var(--mono);font-size:11px;letter-spacing:.1em;
  text-transform:uppercase;color:var(--muted)}
.auth-links a:hover{color:var(--acc)}
.d1{animation-delay:.05s}.d2{animation-delay:.12s}.d3{animation-delay:.19s}
.d4{animation-delay:.26s}.d5{animation-delay:.33s}
"""

# Extra styling for the redesigned waitlist capture + confirmation pages —
# an energized variant of the auth column: amber eyebrow, a "what you get"
# hairline list, and the shared countdown. Appended to AUTH_CSS + COUNTDOWN_CSS.
WAITLIST_CSS = COUNTDOWN_CSS + """
.wl-lead{color:var(--muted);font-size:16px;line-height:1.6;margin:0 0 4px}
.wl-spots{font-family:var(--mono);font-size:11.5px;letter-spacing:.1em;
  text-transform:uppercase;color:var(--acc);margin:14px 0 0}
.wl-note{color:var(--muted);font-size:14px;margin:8px 0 0;font-style:italic}
.wl-perks{list-style:none;margin:30px 0 0;padding:0}
.wl-perks li{padding:13px 0;border-top:1px solid var(--rule);
  display:flex;gap:13px;align-items:baseline}
.wl-perks li:last-child{border-bottom:1px solid var(--rule)}
.wl-perks .n{font-family:var(--mono);font-size:11px;letter-spacing:.14em;
  color:var(--acc);flex:none}
.wl-perks p{margin:0;color:var(--muted);font-size:14px;line-height:1.5}
.wl-perks strong{color:var(--text);font-weight:600}
"""

_WL_PERKS = [
    ("AI", "Every LinkedIn &amp; Indeed posting <strong>scored 0&ndash;100</strong> "
     "against your own words &mdash; no more triaging by hand."),
    ("PUSH", "The real matches land on your <strong>phone</strong> with the score, "
     "the reasoning, and the apply link."),
    ("PDF", "One tap turns your r&eacute;sum&eacute; into a job-specific "
     "<strong>tailored PDF or Word doc</strong> &mdash; cover letter optional."),
]


def _wl_perks_html() -> str:
    return ('<ul class="wl-perks rise d4">'
            + "".join(f'<li><span class="n">{n}</span><p>{p}</p></li>'
                      for n, p in _WL_PERKS) + "</ul>")


def _shell(sub: str, inner: str, h1: str = "") -> str:
    # These pages are indexable (noindex=False) but the visible brand is a
    # <span> masthead, so they had no <h1>. A visually-hidden, keyword-bearing
    # h1 gives crawlers the heading signal without altering the design.
    h1_html = (f'<h1 style="position:absolute;width:1px;height:1px;padding:0;'
               f'margin:-1px;overflow:hidden;clip:rect(0,0,0,0);white-space:'
               f'nowrap;border:0">{esc(h1)}</h1>' if h1 else "")
    return f"""
<main class="auth-wrap">
  <div class="auth-col">
    {h1_html}
    <div class="rise d1">{masthead(52)}</div>
    <p class="auth-sub rise d2">{esc(sub)}</p>
    {inner}
    <div class="rise d5" style="margin-top:30px;font-family:var(--mono);
      font-size:10.5px;letter-spacing:.1em;text-transform:uppercase;color:var(--faint)">
      <a href="/terms" style="color:var(--faint)">Terms</a>
      <span style="margin:0 8px">&middot;</span>
      <a href="/privacy" style="color:var(--faint)">Privacy</a>
    </div>
  </div>
</main>"""


def _field(name, label, typ="text", value="", extra="", cls="d3"):
    return f"""
<label class="field rise {cls}">
  <span class="k">{esc(label)}</span>
  <input type="{typ}" name="{name}" value="{esc(value)}" {extra}>
</label>"""


def _tos_checkbox(cls="d4") -> str:
    """Required-consent checkbox for open-mode signup — links to the real
    /terms and /privacy pages (presentation/html/legal_ui.py)."""
    return f"""
<label class="field rise {cls}" style="display:flex;align-items:flex-start;gap:10px">
  <input type="checkbox" name="tos_accepted" value="true" required style="margin-top:3px">
  <span style="font-size:13px;color:var(--muted)">I agree to the
    <a href="/terms">Terms of Service</a> and <a href="/privacy">Privacy Policy</a></span>
</label>"""


def _turnstile_head(site_key: str) -> str:
    """Script tag for `page()`'s extra_head — "" (no-op) when Turnstile is
    disabled (no site key configured)."""
    if not site_key:
        return ""
    return ('<script src="https://challenges.cloudflare.com/turnstile/v0/'
            'api.js" async defer></script>')


def _turnstile_widget(site_key: str, cls: str = "d4") -> str:
    """The widget div itself — "" (no-op) when Turnstile is disabled."""
    if not site_key:
        return ""
    return (f'<div class="cf-turnstile rise {cls}" '
            f'data-sitekey="{esc(site_key)}"></div>')


def login_page(msg: str = "", kind: str = "error", email: str = "",
               next_url: str = "") -> str:
    inner = f"""
{flash(msg, kind)}
<form method="post" action="/login">
  <input type="hidden" name="next" value="{esc(next_url)}">
  {_field("email", "Email", "email", email, 'required autofocus autocomplete="email"', "d3")}
  {_field("password", "Password", "password", "", 'required autocomplete="current-password"', "d4")}
  <div class="auth-actions rise d5">
    <button class="btn primary" type="submit">Sign in</button>
  </div>
</form>
<div class="auth-links rise d5">
  <a href="/signup">Create account</a>
  <a href="/forgot">Forgot password</a>
</div>"""
    return page("Sign in", _shell("your job-watch ledger", inner,
                h1="Sign in to your AI job-search agent"), AUTH_CSS,
                description="Sign in to Hired Watch — your always-on job-search "
                            "agent with AI scoring and one-tap tailored resumes.",
                path="/login", noindex=False)


def signup_page(msg: str = "", kind: str = "error", email: str = "",
                display_name: str = "", invite_token: str = "",
                signup_mode: str = "invite", turnstile_site_key: str = "") -> str:
    # "waitlist" mode is public like "open" (no shared code field, ToS shown);
    # the per-user invite token rides the hidden field below. Only classic
    # "invite" mode still shows the shared-code field.
    public_mode = signup_mode in ("open", "waitlist")
    token_field = (f'<input type="hidden" name="invite_token" '
                   f'value="{esc(invite_token)}">' if invite_token else "")
    invite_field = "" if public_mode else _field(
        "invite", "Invite code", "password", "", "required", "d4")
    tos_field = _tos_checkbox("d5") if public_mode else ""
    sub = "signup is open" if signup_mode == "open" else "signup is invite-only"
    inner = f"""
{flash(msg, kind)}
<form method="post" action="/signup">
  {token_field}
  {_field("display_name", "Name", "text", display_name, "required", "d3")}
  {_field("email", "Email", "email", email, 'required autocomplete="email"', "d3")}
  {_field("password", "Password (10+ characters)", "password", "",
          'required minlength="10" autocomplete="new-password"', "d4")}
  {invite_field}
  {tos_field}
  {_turnstile_widget(turnstile_site_key, "d5")}
  <div class="auth-actions rise d5">
    <button class="btn primary" type="submit">Create account</button>
  </div>
</form>
<div class="auth-links rise d5">
  <a href="/login">Already have an account</a>
</div>"""
    return page("Create account", _shell(sub, inner,
                h1="Create your Hired Watch account"), AUTH_CSS,
                _turnstile_head(turnstile_site_key),
                description="Create a Hired Watch account: set your search "
                            "criteria once, get AI-scored job matches pushed "
                            "to your phone with tailored resume PDFs.",
                path="/signup", noindex=False)


def waitlist_page(msg: str = "", kind: str = "error", email: str = "",
                  wave: dict | None = None) -> str:
    """Shown at GET /signup once the beta user cap is reached (no invite
    token): capture the address instead of the signup form. `wave` is the
    admin-set next-invite-wave dict (_shared.waitlist_wave) — when it carries a
    date we show a live countdown; otherwise evergreen momentum copy."""
    wave = wave or {}
    nxt = wave.get("next_wave_at") or ""
    spots = wave.get("spots")
    note = wave.get("note") or ""
    if nxt:
        sub = "the next wave is almost here"
        lead = ("Invitations go out in waves. Drop your email and you're first "
                "in line for the next one.")
        timer = countdown(nxt)
        spots_line = (f'<p class="wl-spots rise d3">~{esc(spots)} invites drop '
                      f'next wave</p>' if spots else "")
        note_line = f'<p class="wl-note rise d3">{esc(note)}</p>' if note else ""
        extra_head = COUNTDOWN_JS
    else:
        sub = "invitations go out in waves"
        lead = ("New invites go out every week. The sooner you're on the list, "
                "the sooner you're in.")
        timer = spots_line = note_line = extra_head = ""
    timer_block = (f'<div class="rise d3">{timer}</div>{spots_line}{note_line}'
                   if timer else spots_line + note_line)
    inner = f"""
{flash(msg, kind)}
<p class="wl-lead rise d3">{lead}</p>
{timer_block}
<form method="post" action="/waitlist">
  {_field("email", "Email", "email", email, 'required autofocus autocomplete="email"', "d3")}
  <div class="auth-actions rise d3">
    <button class="btn primary" type="submit">Claim my spot</button>
  </div>
</form>
{_wl_perks_html()}
<div class="auth-links rise d5">
  <a href="/login">Already have an account</a>
</div>"""
    return page("Join the waitlist", _shell(sub, inner,
                h1="Join the Hired Watch waitlist"),
                AUTH_CSS + WAITLIST_CSS, extra_head,
                description="Join the Hired Watch waitlist — an AI job-search "
                            "agent that watches LinkedIn & Indeed, scores every "
                            "posting, and pushes tailored matches to your phone.",
                path="/signup", noindex=False)


def waitlist_joined_page(email: str, wave: dict | None = None) -> str:
    """Celebratory confirmation after joining — keeps momentum with the same
    next-wave countdown and a clear 'what happens next' instead of a dead end."""
    wave = wave or {}
    nxt = wave.get("next_wave_at") or ""
    if nxt:
        wave_line = ('<p class="wl-lead rise d3" style="margin-top:24px">The '
                     'next wave lands in:</p>'
                     f'<div class="rise d3">{countdown(nxt)}</div>')
        extra_head = COUNTDOWN_JS
    else:
        wave_line = extra_head = ""
    inner = f"""
<div class="flash ok rise d3">You're on the watchlist. We'll email
<strong>{esc(email)}</strong> a single-use invite link the moment a spot opens.</div>
{wave_line}
<ul class="wl-perks rise d4">
  <li><span class="n">1</span><p>Watch for an email from Hired Watch &mdash;
    your invite link is <strong>single-use</strong> and tied to this address.</p></li>
  <li><span class="n">2</span><p>Open it, set your password, and describe the
    job you want in <strong>plain words</strong>.</p></li>
  <li><span class="n">3</span><p>The agent starts watching, scoring, and pushing
    matches to your phone &mdash; usually within minutes.</p></li>
</ul>
<div class="auth-actions rise d5" style="margin-top:26px">
  <a class="btn" href="/" style="border:none">&larr; Back to the front page</a>
</div>"""
    return page("You're on the list", _shell("you're on the watchlist", inner),
                AUTH_CSS + WAITLIST_CSS, extra_head)


def check_email_page(email: str, turnstile_site_key: str = "") -> str:
    inner = f"""
<div class="flash ok rise d3">Confirmation sent to {esc(email)} — open the link
to activate your account. It's good for 24 hours.</div>
<form method="post" action="/resend-confirmation" class="rise d4">
  <input type="hidden" name="email" value="{esc(email)}">
  {_turnstile_widget(turnstile_site_key, "d4")}
  <div class="auth-actions">
    <button class="btn" type="submit">Resend email</button>
    <a class="btn" href="/login" style="border:none">Back to sign in</a>
  </div>
</form>"""
    return page("Check your email", _shell("one more step", inner), AUTH_CSS,
                _turnstile_head(turnstile_site_key))


def confirm_result_page(ok: bool) -> str:
    if ok:
        inner = """
<div class="flash ok rise d3">Email confirmed — you're in.</div>
<div class="auth-actions rise d4"><a class="btn primary" href="/welcome">Set up your search</a></div>"""
    else:
        inner = """
<div class="flash error rise d3">That confirmation link is invalid or expired.</div>
<div class="auth-actions rise d4"><a class="btn" href="/login">Back to sign in</a></div>"""
    return page("Email confirmation", _shell("email confirmation", inner), AUTH_CSS)


def forgot_page(msg: str = "", kind: str = "ok", turnstile_site_key: str = "") -> str:
    inner = f"""
{flash(msg, kind)}
<form method="post" action="/forgot">
  {_field("email", "Email", "email", "", 'required autofocus autocomplete="email"', "d3")}
  {_turnstile_widget(turnstile_site_key, "d4")}
  <div class="auth-actions rise d4">
    <button class="btn primary" type="submit">Send reset link</button>
  </div>
</form>
<div class="auth-links rise d5">
  <a href="/login">Back to sign in</a>
</div>"""
    return page("Reset password", _shell("password recovery", inner), AUTH_CSS,
                _turnstile_head(turnstile_site_key))


def reset_page(token: str, msg: str = "", kind: str = "error") -> str:
    inner = f"""
{flash(msg, kind)}
<form method="post" action="/reset">
  <input type="hidden" name="token" value="{esc(token)}">
  {_field("password", "New password (10+ characters)", "password", "",
          'required minlength="10" autofocus autocomplete="new-password"', "d3")}
  <div class="auth-actions rise d4">
    <button class="btn primary" type="submit">Set password</button>
  </div>
</form>"""
    return page("Choose a new password", _shell("password recovery", inner), AUTH_CSS)


def reset_done_page() -> str:
    inner = """
<div class="flash ok rise d3">Password updated. Sign in with the new one.</div>
<div class="auth-actions rise d4"><a class="btn primary" href="/login">Sign in</a></div>"""
    return page("Password updated", _shell("password recovery", inner), AUTH_CSS)
