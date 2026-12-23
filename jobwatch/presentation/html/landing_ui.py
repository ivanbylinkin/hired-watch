"""Public landing page — the broadsheet front page of the ledger.

Shown to anonymous visitors at /. The one indexable content page, so it
carries the real copy: what jobwatch does, how the pipeline works, FAQ.
Structured data (WebApplication + FAQPage) rides along as JSON-LD.
"""
import json

from ...container.config import APP_BASE_URL, SOURCE_URL, TRIAL_DAYS
from .templates import (COUNTDOWN_CSS, COUNTDOWN_JS, countdown, esc, masthead,
                        page)

META_DESCRIPTION = (
    "AI job-search agent that watches LinkedIn & Indeed, sends job alerts for "
    "every new match, and tailors your resume to each one — one tap on your phone."
)

LANDING_CSS = """
/* nameplate header, matched to the signed-in app nav */
.land-top{position:sticky;top:0;z-index:20;display:flex;align-items:center;
  gap:24px;padding:16px 24px;max-width:1060px;margin:0 auto}
.land-topwrap{position:sticky;top:0;z-index:20;
  background:rgba(22,19,16,.72);
  backdrop-filter:saturate(140%) blur(12px);
  -webkit-backdrop-filter:saturate(140%) blur(12px);
  border-bottom:3px double var(--rule-strong);
  animation:navin .5s cubic-bezier(.22,1,.36,1) both}
.land-topwrap::before{content:'';position:absolute;left:0;right:0;top:0;height:2px;
  background:linear-gradient(90deg,var(--acc),var(--acc-dim) 26%,transparent 68%)}
@keyframes navin{from{opacity:0;transform:translateY(-12px)}to{opacity:1;transform:none}}
.land-top .brand{text-decoration:none;line-height:1}
.land-top .brand:hover{text-decoration:none}
.land-top .spacer{flex:1}
.land-top a.navlink{position:relative;font-family:var(--mono);font-size:11.5px;
  letter-spacing:.16em;text-transform:uppercase;color:var(--muted);padding:7px 0;
  transition:color .18s ease}
.land-top a.navlink:hover{color:var(--text);text-decoration:none}
.land-top a.navlink::after{content:'';position:absolute;left:0;right:0;bottom:0;
  height:1px;background:var(--acc);transform:scaleX(0);transform-origin:left;
  transition:transform .3s cubic-bezier(.22,1,.36,1)}
.land-top a.navlink:hover::after{transform:scaleX(1)}
/* primary call-to-action reads as a foil-stamped pill, not a plain link */
.land-top a.navcta{font-family:var(--mono);font-size:11px;letter-spacing:.14em;
  text-transform:uppercase;color:#161310;background:var(--acc);
  padding:9px 16px;transition:background .16s ease}
.land-top a.navcta:hover{background:#f0b355;text-decoration:none}
.land-top a.navcta::after{display:none}
@media(max-width:520px){
  .land-top{gap:16px}
  .land-top a.navlink,.land-top a.navcta{font-size:10.5px;letter-spacing:.1em}
}
.land-wrap{max-width:1060px;margin:0 auto;padding:0 24px 90px}

.hero{padding:88px 0 72px;border-bottom:1px solid var(--rule)}
.hero h1{font-size:clamp(38px,6vw,64px);font-weight:600;max-width:14em;margin:18px 0 26px}
.hero h1 em{font-style:italic;color:var(--acc)}
.hero .lede{font-size:19px;color:var(--muted);max-width:34em;margin:0 0 40px;line-height:1.6}
.hero .cta{display:flex;gap:16px;flex-wrap:wrap;align-items:center}
.hero .fine{font-family:var(--mono);font-size:11px;letter-spacing:.12em;
  text-transform:uppercase;color:var(--faint);margin-top:34px}
.hero-wave{margin:0 0 34px;padding:20px 22px;border:1px solid var(--rule-strong);
  border-left:2px solid var(--acc);background:rgba(232,163,61,.03);
  display:inline-block}
.hero-wave .k{margin:0 0 12px}
.hero-wave .cd{margin:0}

.sect{padding:64px 0;border-bottom:1px solid var(--rule)}
.sect>h2{font-size:30px;margin-bottom:36px}
.steps{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:0}
.step{padding:24px 22px 28px;border-left:1px solid var(--rule)}
.step:first-child{border-left:none;padding-left:0}
.step .no{font-family:var(--mono);font-size:12px;letter-spacing:.18em;color:var(--acc)}
.step h3{font-size:19px;margin:12px 0 8px}
.step p{margin:0;color:var(--muted);font-size:15px;line-height:1.6}
@media(max-width:700px){
  .step{border-left:none;border-top:1px solid var(--rule);padding-left:0}
  .step:first-child{border-top:none}
}

.feats{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));
  gap:26px 44px;margin:0;padding:0;list-style:none}
.feats li{padding-top:14px;border-top:1px solid var(--rule)}
.feats .k{display:block;margin-bottom:6px}
.feats p{margin:0;color:var(--muted);font-size:15px;line-height:1.6}

.faq dt{font-family:var(--serif);font-weight:600;font-size:19px;margin:34px 0 8px}
.faq dt:first-child{margin-top:0}
.faq dd{margin:0;color:var(--muted);max-width:44em;line-height:1.65}

.land-foot{max-width:1060px;margin:0 auto;padding:30px 24px 60px;
  display:flex;align-items:baseline;gap:24px;flex-wrap:wrap}
.land-foot .spacer{flex:1}
.land-foot .fine{font-family:var(--mono);font-size:11px;letter-spacing:.1em;
  color:var(--faint);text-transform:uppercase}
/* --- hero: two-column with a product visual on wide screens ---------- */
.hero-grid{display:grid;grid-template-columns:1.05fr .95fr;gap:56px;
  align-items:center}
.hero-copy .hero-inner{padding:0}
@media(max-width:880px){
  .hero-grid{grid-template-columns:1fr;gap:40px}
  .hero-visual{order:2}
}

/* stat strip — bordered mono small-caps proof points */
.statstrip{list-style:none;display:flex;flex-wrap:wrap;gap:0;margin:34px 0 0;
  padding:0;border:1px solid var(--rule-strong)}
.statstrip li{font-family:var(--mono);font-size:11px;letter-spacing:.1em;
  text-transform:uppercase;color:var(--muted);padding:11px 16px;
  border-left:1px solid var(--rule)}
.statstrip li:first-child{border-left:none}
.statstrip b{color:var(--acc);font-weight:500}
@media(max-width:520px){.statstrip li{padding:9px 12px;font-size:10px}}

/* --- "anatomy of a match" push card --------------------------------- */
.hero-visual{min-width:0}
.matchcard{margin:0;background:var(--surface);border:1px solid var(--rule-strong);
  box-shadow:0 24px 60px -30px rgba(0,0,0,.8);position:relative}
.matchcard::before{content:'';position:absolute;left:0;right:0;top:0;height:2px;
  background:linear-gradient(90deg,var(--acc),var(--acc-dim) 30%,transparent 72%)}
.mc-top{display:flex;justify-content:space-between;align-items:center;
  padding:13px 18px;border-bottom:1px solid var(--rule);
  font-family:var(--mono);font-size:10.5px;letter-spacing:.12em;
  text-transform:uppercase}
.mc-app{color:var(--text)}.mc-app b{color:var(--acc);font-weight:400;margin-right:7px}
.mc-time{color:var(--faint)}
.mc-body{display:flex;gap:16px;align-items:center;padding:18px}
.mc-score{flex:none;width:66px;height:66px;border:1px solid var(--acc-dim);
  border-radius:50%;display:flex;flex-direction:column;align-items:center;
  justify-content:center;background:rgba(232,163,61,.06)}
.mc-n{font-family:var(--mono);font-size:26px;font-weight:500;color:var(--acc);
  line-height:1}
.mc-fit{font-family:var(--mono);font-size:8px;letter-spacing:.18em;
  color:var(--faint)}
.mc-title{font-family:var(--serif);font-weight:600;font-size:19px;color:var(--text)}
.mc-co{font-family:var(--mono);font-size:11.5px;letter-spacing:.04em;
  color:var(--muted);margin-top:4px}
.mc-why{margin:0;padding:0 18px 16px;color:var(--muted);font-size:14px;
  line-height:1.55;font-style:italic}
.mc-actions{display:flex;gap:0;border-top:1px solid var(--rule)}
.mc-btn{flex:1;text-align:center;padding:12px;font-family:var(--mono);
  font-size:10.5px;letter-spacing:.12em;text-transform:uppercase;
  color:var(--muted);border-left:1px solid var(--rule)}
.mc-btn:first-child{border-left:none}
.mc-btn.acc{color:var(--acc)}

/* --- ledger ticker — vertical marquee of scored rows ---------------- */
.ticker{margin-top:14px;height:104px;overflow:hidden;position:relative;
  border:1px solid var(--rule);
  -webkit-mask-image:linear-gradient(transparent,#000 22%,#000 78%,transparent);
  mask-image:linear-gradient(transparent,#000 22%,#000 78%,transparent)}
.ticker-track{animation:tick 16s linear infinite}
.ticker:hover .ticker-track{animation-play-state:paused}
.trow{display:flex;align-items:center;gap:10px;padding:8px 16px;
  border-bottom:1px solid var(--rule);font-family:var(--mono);font-size:11.5px}
.trow .tt{flex:1;color:var(--muted);white-space:nowrap;overflow:hidden;
  text-overflow:ellipsis}
.trow .ts{color:var(--acc);font-weight:500;flex:none}
@keyframes tick{from{transform:translateY(0)}to{transform:translateY(-50%)}}

/* --- animated score meter (Score step) ------------------------------ */
.meter{position:relative;height:8px;margin-top:16px;background:var(--surface2);
  border:1px solid var(--rule)}
.meter-fill{position:absolute;inset:0 auto 0 0;width:var(--to);
  background:linear-gradient(90deg,var(--acc-dim),var(--acc));
  animation:fill 1.3s cubic-bezier(.22,1,.36,1) both;animation-delay:.2s}
.meter-num{position:absolute;right:0;top:-22px;font-family:var(--mono);
  font-size:12px;color:var(--acc)}
@keyframes fill{from{width:0}to{width:var(--to)}}

/* --- who it's for --------------------------------------------------- */
.whofor{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));
  gap:0}
.whofor .w{padding:24px 22px 26px;border-left:1px solid var(--rule);
  transition:background .18s ease}
.whofor .w:first-child{border-left:none;padding-left:0}
.whofor .w:hover{background:rgba(232,163,61,.03)}
.whofor h3{font-size:18px;margin:0 0 8px}
.whofor p{margin:0;color:var(--muted);font-size:15px;line-height:1.6}
@media(max-width:700px){
  .whofor .w{border-left:none;border-top:1px solid var(--rule);padding-left:0}
  .whofor .w:first-child{border-top:none}
}

/* --- micro-interactions on features + steps ------------------------- */
.feats li{transition:transform .18s ease,border-color .18s ease}
.feats li:hover{transform:translateY(-3px);border-top-color:var(--acc)}
.step{transition:background .18s ease}
.sect .steps .step:hover{background:rgba(232,163,61,.03)}

@media (prefers-reduced-motion:reduce){
  .ticker-track{animation:none}
  .meter-fill{animation:none}
}

.d1{animation-delay:.05s}.d2{animation-delay:.12s}.d3{animation-delay:.19s}
.d4{animation-delay:.26s}
"""

_STEPS = [
    ("01", "Watch", "The agent sweeps LinkedIn and Indeed on a schedule — "
     "every new posting that matches your searches enters your ledger, "
     "deduplicated per user."),
    ("02", "Score", "An AI reads each posting against your written criteria "
     "and grades the fit 0–100, so you never triage a hundred listings by hand."),
    ("03", "Push", "Anything above your threshold lands on your phone as a "
     "push notification with the score, the reasoning, and the apply link."),
    ("04", "Tailor", "One tap curates your master resume into a job-specific "
     "one-page PDF or Word doc — plus a cover letter if you want one — "
     "delivered back to your phone."),
]

_FEATURES = [
    ("Your criteria, in plain words", "No checkbox filters. You describe the "
     "job you want; the AI scores against your own words."),
    ("A ledger, not an inbox", "Every scored posting in one searchable, "
     "sortable dashboard — filter by fit, freshness, or tailored status."),
    ("Editor with PDF + DOCX export", "Edit the tailored documents on-site "
     "and re-export a clean one-page PDF or Word file whenever the draft "
     "changes."),
    ("Applying stays yours", "Hired Watch never auto-submits applications — "
     "automation ends at the apply link, where it should."),
]

# Long-tail, high-intent queries. Order roughly by how people search.
_FAQ = [
    ("Is Hired Watch an AI job-search agent?",
     "Yes. It's an always-on agent: you set your criteria once and it watches "
     "the boards on a schedule, has AI score every new posting, sends "
     "job alerts for the real matches, and tailors your resume to each — so "
     "you review a shortlist instead of scrolling listings."),
    ("Is Hired Watch a free job-search automation tool?",
     "There's a free tier to try the watch-and-score pipeline, with paid plans "
     "that unlock higher scoring volume and one-tap resume tailoring. You set "
     "your criteria once and the agent runs on a schedule — no manual "
     "searching."),
    ("Which job boards does it watch — LinkedIn and Indeed?",
     "Yes. It watches LinkedIn and Indeed public listings on a recurring "
     "schedule with per-user deduplication, so the same posting never "
     "notifies you twice."),
    ("How does the AI job scoring work?",
     "You write your criteria in plain language. An AI reads each new posting "
     "against those words and grades the fit 0–100 with a short rationale, so "
     "you never triage a hundred listings by hand."),
    ("How does AI resume tailoring work?",
     "One tap curates your master resume into a one-page document targeted at "
     "a specific posting — reworked bullets and emphasis, not fabricated "
     "experience — plus an optional cover letter."),
    ("Can I export a tailored resume as a PDF or Word doc?",
     "Both. Every tailored resume and cover letter exports as a clean one-page "
     "PDF and as a DOCX (Word) file, and you can edit them on-site and "
     "re-export any time."),
    ("How do job alerts reach my phone?",
     "Via ntfy push notifications. Each alert carries the fit score, the "
     "reasoning, and two actions: open the posting, or tailor your resume "
     "for it."),
    ("Can I get new-job notifications for a specific title or location?",
     "Yes. Your criteria are plain-language, so you can pin a role, seniority, "
     "location, or remote preference, and the scoring uses those words to "
     "decide which new postings are worth a job alert."),
    ("Does Hired Watch apply to jobs for me?",
     "No. It watches, scores, and prepares your documents; you click apply. "
     "Auto-submitting through a logged-in LinkedIn session is a fast path to "
     "an account ban, so that part stays deliberately manual."),
    ("Is my resume data private?",
     "Your resume and criteria are used only to score and tailor for you — "
     "never used to train AI. Scoring runs through zero-data-retention "
     "endpoints where available. You can export or delete everything at any "
     "time."),
]

# Keyword-rich audience section (real <h3> structure for semantic weight).
_WHOFOR = [
    ("Actively job-hunting", "You're applying now and drowning in listings. "
     "Let the agent surface only the postings worth your time, already scored."),
    ("Open to the right move", "Employed but watching. Get a quiet phone nudge "
     "when something genuinely fits — no daily board-scrolling."),
    ("Switching fields", "New target role, unclear filters. Describe the job in "
     "words and let AI judge fit, then tailor your resume to bridge the "
     "gap."),
]


# Sample scored rows for the hero ledger ticker (illustrative, not real data).
_TICKER = [
    ("Senior Product Designer · Figma", 92),
    ("Office Manager · Gusto", 88),
    ("Growth Marketing Lead · Ramp", 71),
    ("Product Manager · Notion", 84),
    ("Design Engineer · Vercel", 90),
    ("Content Strategist · Webflow", 66),
    ("Account Executive · HubSpot", 79),
]


def _match_card() -> str:
    """The 'anatomy of a match' product visual — a faux push notification
    showing what a scored posting looks like (score, rationale, the two real
    actions). Illustrative content, decorative for AT (aria-hidden)."""
    return """
<figure class="matchcard" aria-hidden="true">
  <div class="mc-top"><span class="mc-app"><b>&bull;</b>Hired Watch</span>
    <span class="mc-time">just now</span></div>
  <div class="mc-body">
    <div class="mc-score"><span class="mc-n">92</span><span class="mc-fit">FIT</span></div>
    <div>
      <div class="mc-title">Senior Product Designer</div>
      <div class="mc-co">Figma &middot; Remote (US)</div>
    </div>
  </div>
  <p class="mc-why">&ldquo;Strong match &mdash; 6 yrs product design, deep
    design-systems work, and remote-first, matching your criteria on seniority
    and focus.&rdquo;</p>
  <div class="mc-actions"><span class="mc-btn">Open posting</span>
    <span class="mc-btn acc">Tailor r&eacute;sum&eacute;</span></div>
</figure>"""


def _ticker() -> str:
    rows = "".join(
        f'<div class="trow"><span class="tt">{t}</span>'
        f'<span class="ts">{s}</span></div>' for t, s in _TICKER)
    # duplicated once so the -50% translate loops seamlessly
    return (f'<div class="ticker" aria-hidden="true">'
            f'<div class="ticker-track">{rows}{rows}</div></div>')


def _statstrip() -> str:
    return ('<ul class="statstrip rise d4">'
            '<li><b>2</b> boards watched</li>'
            '<li>scored <b>0&ndash;100</b></li>'
            '<li>pushed in <b>minutes</b></li>'
            '<li><b>PDF + DOCX</b></li></ul>')


def _jsonld() -> str:
    app = {
        "@context": "https://schema.org",
        "@type": "WebApplication",
        "name": "Hired Watch",
        "applicationCategory": "BusinessApplication",
        "operatingSystem": "Web",
        "description": META_DESCRIPTION,
        # Free tier is real (see _FAQ); a price:0 Offer is truthful and makes
        # the app eligible for rich results. Do NOT add aggregateRating until
        # real reviews exist — fabricated ratings get the site penalized.
        "offers": {
            "@type": "Offer",
            "price": "0",
            "priceCurrency": "USD",
        },
    }
    org = {
        "@context": "https://schema.org",
        "@type": "Organization",
        "name": "Hired Watch",
        # Add real social profile URLs here once they exist, e.g.
        # "sameAs": ["https://www.linkedin.com/company/...", "https://x.com/..."],
    }
    site = {
        "@context": "https://schema.org",
        "@type": "WebSite",
        "name": "Hired Watch",
    }
    if APP_BASE_URL:
        app["url"] = APP_BASE_URL + "/"
        org["url"] = APP_BASE_URL + "/"
        org["logo"] = APP_BASE_URL + "/static/og.png"
        site["url"] = APP_BASE_URL + "/"
    faq = {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [{
            "@type": "Question",
            "name": q,
            "acceptedAnswer": {"@type": "Answer", "text": a},
        } for q, a in _FAQ],
    }
    return "".join(
        f'<script type="application/ld+json">{json.dumps(d)}</script>'
        for d in (org, site, app, faq))


def public_header(cta_label: str = "Create account",
                  cta_href: str = "/signup") -> str:
    """The anonymous page header (masthead + Pricing/Sign in + a foil CTA).
    Shared by the landing page and the logged-out pricing page so they read as
    the same site. Pair with LANDING_CSS (it styles .land-top/.navcta/.fine)."""
    return f"""
<div class="land-topwrap">
<header class="land-top">
  <a class="brand" href="/">{masthead(25)}</a>
  <span class="spacer"></span>
  <a class="navlink" href="/pricing">Pricing</a>
  <a class="navlink" href="/login">Sign in</a>
  <a class="navcta" href="{cta_href}">{cta_label}</a>
</header>
</div>"""


def public_footer() -> str:
    """The anonymous page footer, shared by the landing + pricing pages."""
    return f"""
<footer class="land-foot">
  {masthead(20)}
  <span class="spacer"></span>
  <a class="fine" href="/pricing">Pricing</a>
  <a class="fine" href="/login">Sign in</a>
  <a class="fine" href="/signup">Create account</a>
  <a class="fine" href="{esc(SOURCE_URL)}">GitHub</a>
  <a class="fine" href="/terms">Terms</a>
  <a class="fine" href="/privacy">Privacy</a>
</footer>"""


def render_landing(waitlist_mode: bool = False, wave: dict | None = None) -> str:
    """`waitlist_mode` (beta cap active and reached — the route decides) swaps
    the hero CTA to waitlist capture and, when `wave` carries an admin-set
    date, adds a scarcity eyebrow + compact countdown to the next invite wave.
    With waitlist_mode False the wave arguments have no effect."""
    def _step(no, name, desc):
        # the Score step carries an animated 0→100 fit meter
        meter = ('<div class="meter"><span class="meter-fill" style="--to:92%">'
                 '</span><span class="meter-num">92 / 100</span></div>'
                 if name == "Score" else "")
        return (f'<div class="step"><span class="no">{no}</span>'
                f'<h3>{name}</h3><p>{desc}</p>{meter}</div>')
    steps = "".join(_step(*s) for s in _STEPS)
    feats = "".join(f"""
    <li><span class="k acc">{name}</span><p>{desc}</p></li>"""
                    for name, desc in _FEATURES)
    faq = "".join(f"<dt>{q}</dt><dd>{a}</dd>" for q, a in _FAQ)
    whofor = "".join(f'<div class="w"><h3>{t}</h3><p>{d}</p></div>'
                     for t, d in _WHOFOR)
    cta_label = "Join waitlist" if waitlist_mode else "Create account"

    # Waitlist-mode-only scarcity hero: a compact countdown to the next invite
    # wave (admin-set). No date set → no block, evergreen hero.
    wave = wave or {}
    wave_at = wave.get("next_wave_at") if waitlist_mode else ""
    if wave_at:
        spots = wave.get("spots")
        spots_txt = f" &middot; ~{spots} invites" if spots else ""
        wave_block = (f'<div class="hero-wave rise d3">'
                      f'<p class="k acc">Next invite wave{spots_txt}</p>'
                      f'{countdown(wave_at, compact=True)}</div>')
    else:
        wave_block = ""

    # Hero CTA: waitlist mode keeps the single waitlist button; open signup
    # gets the two-CTA push (free account + 7-day Premium trial). Beta status is
    # NOT surfaced here — the "free in beta" notice lives only on /pricing.
    if waitlist_mode:
        cta_block = (f'<a class="btn primary" href="/signup">{cta_label}</a>'
                     f'<a class="btn" href="/login">Sign in</a>')
    else:
        cta_block = ('<a class="btn primary" href="/signup">Start free</a>'
                     f'<a class="btn" href="/signup?intent=trial">'
                     f'Start {TRIAL_DAYS}-day Premium trial</a>')

    body = f"""
{public_header(cta_label)}
<main class="land-wrap">
  <section class="hero">
    <div class="hero-grid">
      <div class="hero-copy">
        <p class="k acc rise d1">AI job-search agent · job alerts · tailored resumes</p>
        <h1 class="rise d2">The boards are watched. <em>You get the shortlist.</em></h1>
        <p class="lede rise d3">Hired Watch is an always-on AI job-search agent. It
          sweeps LinkedIn and Indeed, scores every new posting against your
          criteria with AI, and pushes the real matches to your phone — each
          one a tap away from a resume tailored to that exact job.</p>
        {wave_block}
        <div class="cta rise d4">
          {cta_block}
        </div>
        {_statstrip()}
      </div>
      <aside class="hero-visual rise d3">
        {_match_card()}
        {_ticker()}
      </aside>
    </div>
  </section>

  <section class="sect">
    <h2>How it works</h2>
    <div class="steps">{steps}</div>
  </section>

  <section class="sect">
    <h2>Built for the search, not the scroll</h2>
    <ul class="feats">{feats}</ul>
  </section>

  <section class="sect">
    <h2>Who it's for</h2>
    <div class="whofor">{whofor}</div>
  </section>

  <section class="sect">
    <h2>Questions</h2>
    <dl class="faq">{faq}</dl>
  </section>
</main>
{public_footer()}"""

    extra_css = LANDING_CSS + (COUNTDOWN_CSS if wave_at else "")
    extra_head = _jsonld() + (COUNTDOWN_JS if wave_at else "")
    return page(
        "Hired Watch", body, extra_css, extra_head,
        full_title="Hired Watch — AI Job-Search Agent & Job Alerts",
        description=META_DESCRIPTION, path="/", noindex=False)
