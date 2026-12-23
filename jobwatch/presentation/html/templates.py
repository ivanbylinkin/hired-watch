"""Editorial-dark design system: tokens, base layout, shared components.

Every page is server-rendered from Python strings — no build step. The look:
warm ink-black ground with paper grain, hairline rules instead of cards,
Fraunces italic masthead, IBM Plex Mono small-caps for data, amber used
sparingly like a foil stamp.
"""
import html as _html
from string import Template

from ...container import config, sunset
from ...container.config import APP_BASE_URL, BILLING_ENABLED

# SVG turbulence noise, tiled — the "paper grain" over the ink ground
_GRAIN = ("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' "
          "width='160' height='160'%3E%3Cfilter id='n'%3E%3CfeTurbulence "
          "type='fractalNoise' baseFrequency='0.9' numOctaves='2'/%3E%3C/filter%3E"
          "%3Crect width='160' height='160' filter='url(%23n)' opacity='0.35'/%3E"
          "%3C/svg%3E")

# Brand favicon, inline as a data URI — a "watch" lens on the ink ground:
# a cream hairline ring around an amber foil pupil, echoing the masthead's
# amber period. No static file / route needed; every page inlines it.
_FAVICON = ("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' "
            "viewBox='0 0 32 32'%3E%3Crect width='32' height='32' rx='7' "
            "fill='%23161310'/%3E%3Ccircle cx='16' cy='16' r='9' fill='none' "
            "stroke='%23ece5da' stroke-width='1.6' opacity='.55'/%3E"
            "%3Ccircle cx='16' cy='16' r='4.6' fill='%23e8a33d'/%3E%3C/svg%3E")

BASE_CSS = """
@font-face{font-family:'Fraunces';src:url('/static/fonts/fraunces-400.woff2') format('woff2');font-weight:400;font-style:normal;font-display:swap}
@font-face{font-family:'Fraunces';src:url('/static/fonts/fraunces-600.woff2') format('woff2');font-weight:600;font-style:normal;font-display:swap}
@font-face{font-family:'Fraunces';src:url('/static/fonts/fraunces-400-italic.woff2') format('woff2');font-weight:400;font-style:italic;font-display:swap}
@font-face{font-family:'Fraunces';src:url('/static/fonts/fraunces-600-italic.woff2') format('woff2');font-weight:600;font-style:italic;font-display:swap}
@font-face{font-family:'Source Sans 3';src:url('/static/fonts/sourcesans3-400.woff2') format('woff2');font-weight:400;font-display:swap}
@font-face{font-family:'Source Sans 3';src:url('/static/fonts/sourcesans3-600.woff2') format('woff2');font-weight:600;font-display:swap}
@font-face{font-family:'IBM Plex Mono';src:url('/static/fonts/ibmplexmono-400.woff2') format('woff2');font-weight:400;font-display:swap}
@font-face{font-family:'IBM Plex Mono';src:url('/static/fonts/ibmplexmono-500.woff2') format('woff2');font-weight:500;font-display:swap}

:root{
  --bg:#161310; --surface:#1e1a16; --surface2:#26211b;
  --rule:#2c261f; --rule-strong:#3a322a;
  --text:#ece5da; --muted:#9a8f80; --faint:#6b6257;
  --acc:#e8a33d; --acc-dim:#a8770f; --danger:#c65f3f; --ok:#8aa86b;
  --serif:'Fraunces',Georgia,serif;
  --sans:'Source Sans 3',system-ui,sans-serif;
  --mono:'IBM Plex Mono',ui-monospace,monospace;
}
*{box-sizing:border-box}
html{height:100%}
body{
  margin:0;min-height:100%;background:var(--bg);color:var(--text);
  font-family:var(--sans);font-size:16px;line-height:1.55;
  -webkit-font-smoothing:antialiased;
  overflow-wrap:break-word;
}
/* responsive guards — nothing should push the page wider than the device.
   (No overflow-x:hidden on html/body: it would break the sticky nav + rail.) */
img,svg,video,canvas{max-width:100%;height:auto}
pre{max-width:100%;overflow-x:auto}
body::before{
  content:'';position:fixed;inset:0;pointer-events:none;z-index:1;
  background-image:url("GRAIN_URI");opacity:.05;mix-blend-mode:overlay;
}
body::after{
  content:'';position:fixed;inset:0;pointer-events:none;z-index:1;
  background:radial-gradient(ellipse 120% 90% at 50% 0%,transparent 55%,rgba(0,0,0,.45));
}
main,header,footer{position:relative;z-index:2}
a{color:var(--acc);text-decoration:none}
a:hover{text-decoration:underline;text-underline-offset:3px}
h1,h2,h3{font-family:var(--serif);font-weight:600;line-height:1.15;margin:0 0 .5em}

/* --- masthead ------------------------------------------------------ */
.masthead{font-family:var(--serif);font-style:italic;font-weight:600;
  color:var(--text);letter-spacing:-0.01em;white-space:nowrap}
.masthead .lead{font-style:normal;font-weight:400;letter-spacing:.01em}
.masthead .foil{color:var(--acc);font-style:normal}

/* --- mono small-caps labels ---------------------------------------- */
.k{font-family:var(--mono);font-size:11px;letter-spacing:.14em;
  text-transform:uppercase;color:var(--muted)}
.k.acc{color:var(--acc)}

/* --- buttons -------------------------------------------------------- */
.btn{display:inline-block;font-family:var(--mono);font-size:12px;
  letter-spacing:.12em;text-transform:uppercase;cursor:pointer;
  padding:11px 22px;border:1px solid var(--rule-strong);
  background:transparent;color:var(--text);transition:all .15s ease}
.btn:hover{border-color:var(--acc);color:var(--acc);text-decoration:none}
.btn.primary{background:var(--acc);border-color:var(--acc);color:#161310;font-weight:500}
.btn.primary:hover{background:#f0b355;color:#161310}
.btn.danger{border-color:var(--danger);color:var(--danger)}
.btn.danger:hover{background:var(--danger);color:#161310}
.btn:disabled{opacity:.45;cursor:default}
.btn.small{padding:7px 14px;font-size:11px}

/* --- forms ----------------------------------------------------------- */
label.field{display:block;margin:22px 0}
label.field .k{display:block;margin-bottom:6px}
input[type=text],input[type=email],input[type=password],input[type=number]{
  width:100%;background:transparent;border:none;color:var(--text);
  border-bottom:1px solid var(--rule-strong);padding:8px 2px;font:inherit;
  border-radius:0;transition:border-color .15s}
input:focus{outline:none;border-bottom-color:var(--acc)}
textarea{
  width:100%;background:var(--surface);border:1px solid var(--rule);
  color:var(--text);padding:12px;font-family:var(--mono);font-size:13px;
  line-height:1.6;border-radius:0;resize:vertical}
textarea:focus{outline:none;border-color:var(--acc-dim)}
input[type=checkbox]{accent-color:var(--acc);width:16px;height:16px}
::placeholder{color:var(--faint)}

/* --- flash / notice -------------------------------------------------- */
.flash{font-family:var(--mono);font-size:12.5px;letter-spacing:.03em;
  padding:12px 16px;margin:18px 0;border-left:2px solid var(--acc);
  background:var(--surface);color:var(--text)}
.flash.error{border-left-color:var(--danger);color:#e8b5a3}
.flash.ok{border-left-color:var(--ok)}

/* --- rules ----------------------------------------------------------- */
.rule{border:0;border-top:1px solid var(--rule);margin:0}

/* --- load animation --------------------------------------------------- */
@keyframes rise{from{opacity:0;transform:translateY(14px)}to{opacity:1;transform:none}}
.rise{animation:rise .55s cubic-bezier(.22,1,.36,1) both}
@media (prefers-reduced-motion:reduce){
  .rise{animation:none}
  *{transition-duration:0s!important}
}

/* --- feedback widget (site-wide, injected by page()) ------------------ */
.fbw-btn{position:fixed;right:20px;bottom:20px;z-index:200;
  font-family:var(--mono);font-size:11px;letter-spacing:.08em;
  text-transform:uppercase;padding:10px 16px;border:1px solid var(--rule-strong);
  background:var(--surface);color:var(--muted);cursor:pointer;
  box-shadow:0 2px 10px rgba(0,0,0,.35)}
.fbw-btn:hover{color:var(--acc);border-color:var(--acc-dim)}
.fbw-modal:not([hidden]){position:fixed;inset:0;z-index:201;background:rgba(0,0,0,.55);
  display:flex;align-items:center;justify-content:center;padding:20px}
.fbw-card{position:relative;width:100%;max-width:400px;background:var(--surface);
  border:1px solid var(--rule-strong);padding:24px}
.fbw-card h3{margin:0 0 6px;font-size:17px;font-weight:normal;color:var(--text)}
.fbw-note{margin:0 0 14px;color:var(--muted);font-size:13px;line-height:1.5}
.fbw-card textarea,.fbw-card input{width:100%;background:var(--bg);
  border:1px solid var(--rule-strong);color:var(--text);font:inherit;
  padding:9px 10px;margin:0 0 10px;resize:vertical;box-sizing:border-box}
.fbw-card textarea:focus,.fbw-card input:focus{outline:none;border-color:var(--acc-dim)}
.fbw-send{width:100%;font-family:var(--mono);font-size:11px;letter-spacing:.08em;
  text-transform:uppercase;padding:10px;border:1px solid var(--acc-dim);
  background:transparent;color:var(--acc);cursor:pointer}
.fbw-send:disabled{opacity:.5;cursor:default}
.fbw-close{position:absolute;top:10px;right:10px;background:none;border:none;
  color:var(--faint);font-size:20px;line-height:1;cursor:pointer;padding:4px}
.fbw-status{margin:10px 0 0;font-size:12px;color:var(--ok)}
@media(max-width:480px){.fbw-btn{right:14px;bottom:14px;padding:9px 13px}}
""".replace("GRAIN_URI", _GRAIN)

# Persistent site-wide feedback button + modal, appended to every page's body
# by page() below — a beta-feedback intake reachable from anywhere, logged in
# or not. Posts JSON to POST /api/feedback (presentation/http/public_routes.py);
# that route resolves the session cookie itself (if any) to attach a user_id,
# so this markup needs no server-side login-state branching.
_FEEDBACK_WIDGET = """
<div id="fbw">
  <button type="button" class="fbw-btn" onclick="document.getElementById('fbw-modal').hidden=false;document.getElementById('fbw-msg').focus();">Feedback</button>
  <div id="fbw-modal" class="fbw-modal" hidden>
    <div class="fbw-card">
      <button type="button" class="fbw-close" aria-label="Close" onclick="document.getElementById('fbw-modal').hidden=true;">&times;</button>
      <h3>Send feedback</h3>
      <p class="fbw-note">Bugs, ideas, anything on your mind &mdash; goes straight to the team.</p>
      <textarea id="fbw-msg" rows="5" maxlength="4000" placeholder="What's on your mind?"></textarea>
      <input id="fbw-email" type="email" placeholder="Email (optional, if you want a reply)">
      <button type="button" class="fbw-send" id="fbw-send-btn">Send</button>
      <p id="fbw-status" class="fbw-status" hidden></p>
    </div>
  </div>
</div>
<script>
(function(){
  var btn=document.getElementById('fbw-send-btn');
  if(!btn)return;
  btn.addEventListener('click', function(){
    var msgEl=document.getElementById('fbw-msg');
    var msg=msgEl.value.trim();
    if(!msg)return;
    var email=document.getElementById('fbw-email').value.trim();
    var status=document.getElementById('fbw-status');
    btn.disabled=true;
    fetch('/api/feedback',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({message:msg,email:email,page_path:location.pathname})})
      .then(function(r){return r.ok;})
      .catch(function(){return false;})
      .then(function(ok){
        status.hidden=false;
        status.textContent=ok?'Thanks \\u2014 sent.':'Something went wrong \\u2014 try again.';
        btn.disabled=false;
        if(ok){
          msgEl.value='';
          document.getElementById('fbw-email').value='';
          setTimeout(function(){document.getElementById('fbw-modal').hidden=true;status.hidden=true;},1400);
        }
      });
  });
})();
</script>"""

_PAGE = Template("""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="theme-color" content="#161310">
<link rel="icon" href="FAVICON_URI">
<link rel="apple-touch-icon" href="FAVICON_URI">
<link rel="manifest" href="/manifest.webmanifest">
<link rel="preload" href="/static/fonts/fraunces-600.woff2" as="font" type="font/woff2" crossorigin>
<link rel="preload" href="/static/fonts/sourcesans3-400.woff2" as="font" type="font/woff2" crossorigin>
<title>$title</title>
$seo<style>$base_css$extra_css</style>
$extra_head
</head>
<body>
$body
</body>
</html>""".replace("FAVICON_URI", _FAVICON))


def esc(s) -> str:
    return _html.escape(str(s if s is not None else ""))


def page(title: str, body: str, extra_css: str = "", extra_head: str = "", *,
         description: str = "", path: str | None = None, noindex: bool = True,
         full_title: str = "") -> str:
    """Render the HTML shell.

    Pages are private by default (robots noindex). Public pages pass
    noindex=False plus a description and canonical path so crawlers and
    link previews get real metadata.
    """
    doc_title = full_title or f"{title} · Hired Watch"
    seo = []
    if description:
        seo.append(f'<meta name="description" content="{esc(description)}">')
    if noindex:
        seo.append('<meta name="robots" content="noindex, nofollow">')
    else:
        url = f"{APP_BASE_URL}{path}" if (APP_BASE_URL and path is not None) else ""
        # A social preview image only works with an absolute URL, so it (and
        # the large Twitter card) ride along only when APP_BASE_URL is set —
        # same guard as the canonical/og:url below. static/og.png is a
        # committed 1200x630 branded card.
        img = f"{APP_BASE_URL}/static/og.png" if APP_BASE_URL else ""
        if url:
            seo.append(f'<link rel="canonical" href="{esc(url)}">')
            seo.append(f'<meta property="og:url" content="{esc(url)}">')
        seo.append('<meta property="og:type" content="website">')
        seo.append('<meta property="og:site_name" content="Hired Watch">')
        seo.append(f'<meta property="og:title" content="{esc(doc_title)}">')
        seo.append('<meta name="twitter:card" content="'
                   + ('summary_large_image' if img else 'summary') + '">')
        seo.append(f'<meta name="twitter:title" content="{esc(doc_title)}">')
        if description:
            seo.append(f'<meta property="og:description" content="{esc(description)}">')
            seo.append(f'<meta name="twitter:description" content="{esc(description)}">')
        if img:
            seo.append(f'<meta property="og:image" content="{esc(img)}">')
            seo.append('<meta property="og:image:width" content="1200">')
            seo.append('<meta property="og:image:height" content="630">')
            seo.append(f'<meta name="twitter:image" content="{esc(img)}">')
    seo_html = "".join(t + "\n" for t in seo)
    # The feedback widget rides along on every page — see _FEEDBACK_WIDGET's
    # docstring above for why it needs no per-page wiring.
    return _PAGE.substitute(title=esc(doc_title), seo=seo_html, base_css=BASE_CSS,
                            extra_css=extra_css, extra_head=extra_head,
                            body=body + _FEEDBACK_WIDGET)


def masthead(size_px: int = 30) -> str:
    return (f'<span class="masthead" style="font-size:{size_px}px">'
            f'<span class="lead">Hired</span> Watch<span class="foil">.</span></span>')


def flash(msg: str, kind: str = "") -> str:
    if not msg:
        return ""
    return f'<div class="flash {esc(kind)}">{esc(msg)}</div>'


# ---- countdown ---------------------------------------------------------
# A shared, dependency-free countdown to a UTC deadline, used by the waitlist
# capture page and the waitlist-mode landing hero. The server injects an ISO
# instant (…Z); the client ticks it once a second and, on reaching zero, swaps
# the digit grid for a "going out now" line. No animation to gate on
# prefers-reduced-motion (numbers only), so it's motion-safe as-is.

COUNTDOWN_CSS = """
.cd{margin:24px 0}
.cd-grid{display:inline-flex;border:1px solid var(--rule-strong)}
.cd-cell{display:flex;flex-direction:column;align-items:center;gap:6px;
  padding:13px 16px;min-width:62px;border-left:1px solid var(--rule)}
.cd-cell:first-child{border-left:none}
.cd-n{font-family:var(--mono);font-size:28px;font-weight:500;line-height:1;
  color:var(--acc);font-variant-numeric:tabular-nums}
.cd-l{font-family:var(--mono);font-size:9px;letter-spacing:.16em;
  text-transform:uppercase;color:var(--faint)}
.cd-done{font-family:var(--mono);font-size:13px;letter-spacing:.03em;
  color:var(--acc);margin:0}
.cd.compact .cd-cell{padding:8px 11px;min-width:46px}
.cd.compact .cd-n{font-size:19px}
.cd.compact .cd-l{font-size:8.5px}
@media(max-width:520px){
  .cd-cell{padding:11px 11px;min-width:50px}.cd-n{font-size:23px}
}
"""

COUNTDOWN_JS = """<script>
(function(){
  function pad(n){return (n<10?'0':'')+n;}
  function tick(el){
    var t=Date.parse(el.getAttribute('data-deadline'));
    if(isNaN(t))return true;
    var grid=el.querySelector('.cd-grid'), done=el.querySelector('.cd-done');
    var diff=t-Date.now();
    if(diff<=0){if(grid)grid.hidden=true;if(done)done.hidden=false;return true;}
    var s=Math.floor(diff/1000);
    var d=Math.floor(s/86400);s-=d*86400;
    var h=Math.floor(s/3600);s-=h*3600;
    var m=Math.floor(s/60);s-=m*60;
    function set(u,v){var n=el.querySelector('[data-u="'+u+'"]');if(n)n.textContent=v;}
    set('d',d);set('h',pad(h));set('m',pad(m));set('s',pad(s));
    return false;
  }
  document.querySelectorAll('.cd[data-deadline]').forEach(function(el){
    if(tick(el))return;
    var iv=setInterval(function(){if(tick(el))clearInterval(iv);},1000);
  });
})();
</script>"""


def countdown(iso: str, *, compact: bool = False) -> str:
    """Markup for a countdown to `iso` (a UTC ISO instant). Empty string for a
    falsy iso so callers can drop it in unconditionally. Pair with
    COUNTDOWN_CSS (extra_css) and COUNTDOWN_JS (extra_head)."""
    if not iso:
        return ""
    cls = "cd compact" if compact else "cd"

    def cell(u, label):
        return (f'<div class="cd-cell"><span class="cd-n" data-u="{u}">--</span>'
                f'<span class="cd-l">{label}</span></div>')
    return (f'<div class="{cls}" data-deadline="{esc(iso)}">'
            f'<div class="cd-grid">{cell("d", "Days")}{cell("h", "Hrs")}'
            f'{cell("m", "Min")}{cell("s", "Sec")}</div>'
            f'<p class="cd-done" hidden>Invites are going out now &mdash; '
            f'watch your inbox.</p></div>')


# ---- beta banner --------------------------------------------------------
# A slim strip for the pricing page while admin-set beta mode is on:
# "everything's free in beta". Pair with BETA_BANNER_CSS.

BETA_BANNER_CSS = """
.beta-banner{display:flex;flex-wrap:wrap;align-items:center;gap:8px 18px;
  justify-content:center;text-align:center;
  border:1px solid var(--acc-dim);background:rgba(232,163,61,.05);
  padding:14px 20px;margin:0 auto 8px;max-width:1060px}
.beta-banner .bk{font-family:var(--mono);font-size:10px;letter-spacing:.16em;
  text-transform:uppercase;color:var(--acc);border:1px solid var(--acc-dim);
  padding:3px 8px}
.beta-banner .bmsg{color:var(--text);font-size:14px;line-height:1.5}
"""


def beta_banner(active: bool) -> str:
    """The 'free during beta' strip. `active` is the already-resolved beta
    state (see presentation/http/_shared.beta_active_now). Empty string when
    beta is off, so callers drop it in unconditionally. Pair with
    BETA_BANNER_CSS."""
    if not active:
        return ""
    return ('<div class="beta-banner"><span class="bk">Beta</span>'
            "<span class=\"bmsg\">Free while we're in beta — every plan is "
            "unlocked, no card needed. You'll keep the Free plan when beta ends "
            "unless you upgrade.</span></div>")


# ---- app chrome (nav bar for logged-in pages) ---------------------------

NAV_CSS = """
/* --- nameplate nav ---------------------------------------------------
   A newspaper nameplate: a sticky frosted bar capped by a thin amber foil
   rule and closed by a classic double hairline. Links draw an amber
   underline on hover/active; the signed-in reader sits at the right as an
   italic byline. Collapses to a CSS-only disclosure menu on narrow screens. */
.topnav{position:sticky;top:0;z-index:20;
  background:rgba(22,19,16,.72);
  backdrop-filter:saturate(140%) blur(12px);
  -webkit-backdrop-filter:saturate(140%) blur(12px);
  border-bottom:3px double var(--rule-strong);
  animation:navin .5s cubic-bezier(.22,1,.36,1) both}
.topnav::before{content:'';position:absolute;left:0;right:0;top:0;height:2px;
  background:linear-gradient(90deg,var(--acc),var(--acc-dim) 26%,transparent 68%)}
@keyframes navin{from{opacity:0;transform:translateY(-12px)}to{opacity:1;transform:none}}
.navrow{display:flex;align-items:center;gap:30px;max-width:1060px;
  margin:0 auto;padding:16px 24px}
.navrow .brand{text-decoration:none;line-height:1}
.navrow .brand .masthead{font-size:25px}
.navrow .brand:hover{text-decoration:none}

.navwrap{flex:1;min-width:0}
.navwrap>summary{list-style:none;display:none}
.navwrap>summary::-webkit-details-marker{display:none}
.navset{display:flex;align-items:center;gap:30px;width:100%}
.navset .navspace{flex:1}

a.navlink{position:relative;font-family:var(--mono);font-size:11.5px;
  letter-spacing:.16em;text-transform:uppercase;color:var(--muted);
  padding:7px 0;transition:color .18s ease;
  animation:navin .5s cubic-bezier(.22,1,.36,1) both}
a.navlink:hover{color:var(--text);text-decoration:none}
a.navlink::after{content:'';position:absolute;left:0;right:0;bottom:0;height:1px;
  background:var(--acc);transform:scaleX(0);transform-origin:left;
  transition:transform .3s cubic-bezier(.22,1,.36,1)}
a.navlink:hover::after,a.navlink.on::after{transform:scaleX(1)}
a.navlink.on{color:var(--text)}
/* staggered reveal of the link row */
.navset a.navlink:nth-of-type(1){animation-delay:.05s}
.navset a.navlink:nth-of-type(2){animation-delay:.10s}
.navset a.navlink:nth-of-type(3){animation-delay:.15s}
.navset a.navlink:nth-of-type(4){animation-delay:.20s}

.folio{font-family:var(--serif);font-style:italic;font-size:15px;
  color:var(--muted);white-space:nowrap}
.folio .foil{color:var(--acc);font-style:normal;margin-right:7px}
.navset form{margin:0}

/* --- desktop: <details> is only a wrapper — always show the full row.
   A closed <details> paints just its <summary>, and the summary is hidden
   above 760px, so without this override the entire nav vanishes on desktop.
   The ::details-content rule undoes newer Chrome's content-visibility hiding;
   the display override covers engines that hide closed content another way. */
@media (min-width:761px){
  .navwrap>.navset{display:flex!important}
  .navwrap::details-content{content-visibility:visible!important}
}

/* --- mobile: collapse to a disclosure menu --------------------------- */
@media (max-width:760px){
  .navrow{gap:16px}
  .navwrap>summary{display:inline-flex;align-items:center;gap:9px;float:right;
    cursor:pointer;font-family:var(--mono);font-size:11px;letter-spacing:.16em;
    text-transform:uppercase;color:var(--muted);padding:7px 2px}
  .navwrap>summary:hover{color:var(--acc)}
  .navwrap>summary .rules{display:inline-block;width:18px;height:9px;position:relative}
  .navwrap>summary .rules::before,.navwrap>summary .rules::after{content:'';
    position:absolute;left:0;right:0;height:1px;background:currentColor}
  .navwrap>summary .rules::before{top:1px}.navwrap>summary .rules::after{bottom:1px}
  .navwrap[open]>summary{color:var(--acc)}
  .navwrap:not([open]) .navset{display:none}
  .navset{position:absolute;left:0;right:0;top:100%;flex-direction:column;
    align-items:flex-start;gap:0;padding:8px 24px 20px;
    background:rgba(22,19,16,.94);
    backdrop-filter:saturate(140%) blur(12px);
    -webkit-backdrop-filter:saturate(140%) blur(12px);
    border-bottom:1px solid var(--rule)}
  .navset a.navlink{width:100%;padding:14px 0;border-bottom:1px solid var(--rule);
    animation:none}
  .navset a.navlink::after{display:none}
  .navset a.navlink.on{color:var(--acc)}
  .navset .navspace{display:none}
  .folio{padding:16px 0 4px}
  .navset form{padding-top:8px}
}
@media (prefers-reduced-motion:reduce){
  .topnav,.navset a.navlink{animation:none}
}

.wrap{max-width:1060px;margin:0 auto;padding:34px 24px 80px}
"""


def subscribe_banner(message: str) -> str:
    """A small flash banner with a "See plans" link to /pricing, where the
    user picks a tier (checkout needs a chosen tier now, so this links to the
    tier cards rather than POSTing checkout directly).

    Used by /welcome's post-confirm interstitial (wizard_ui.render_welcome) to
    nudge a Free user toward a paid plan. Only ever rendered when
    container.config.BILLING_ENABLED is True (callers pass "" otherwise), so
    this never appears in a household deployment or the existing test suite.
    """
    return f"""
<div class="flash" style="max-width:1060px;margin:18px auto 0;display:flex;
  align-items:center;gap:14px;flex-wrap:wrap">
  <span>{esc(message)}</span>
  <a class="btn small primary" href="/pricing">See plans</a>
</div>"""


def sunset_banner() -> str:
    """Shutdown notice under the signed-in nav; "" unless SUNSET_DATE is set.
    Styled inline because nav() is used by pages with different CSS bundles."""
    if not sunset.closing():
        return ""
    date = sunset.date_text()
    msg = (f"Hired Watch shut down on {date}." if sunset.ended()
           else f"Hired Watch is shutting down. The last day is {date}.")
    return (
        '<div role="status" style="border-bottom:1px solid var(--acc-dim);'
        'background:rgba(232,163,61,.07);padding:12px 24px;text-align:center;'
        f'font-size:14px">{msg} '
        '<a href="/api/account/export">Export your data</a> or '
        f'<a href="{esc(config.SOURCE_URL)}">run your own copy</a>.</div>')


def nav(user: dict, active: str) -> str:
    def link(href, label, key):
        cls = "navlink on" if key == active else "navlink"
        return f'<a class="{cls}" href="{href}">{label}</a>'
    name = esc(user.get("display_name") or user.get("email", ""))
    # Pricing is a billing surface — hidden entirely in household deployments
    # (BILLING_ENABLED off) so no upsell chrome leaks there.
    pricing = link("/pricing", "Pricing", "pricing") if BILLING_ENABLED and not sunset.closing() else ""
    return f"""
<header class="topnav">
  <div class="navrow">
    <a class="brand" href="/">{masthead(25)}</a>
    <details class="navwrap">
      <summary aria-label="Menu"><span class="rules"></span>Menu</summary>
      <nav class="navset">
        {link("/", "Jobs", "jobs")}
        {link("/found", "Evaluate", "found")}
        {link("/settings", "Settings", "settings")}
        {pricing}
        <span class="navspace"></span>
        <span class="folio"><span class="foil">&bull;</span>{name}</span>
        <form method="post" action="/logout">
          <button class="btn small" type="submit">Log out</button>
        </form>
      </nav>
    </details>
  </div>
</header>{sunset_banner()}"""
