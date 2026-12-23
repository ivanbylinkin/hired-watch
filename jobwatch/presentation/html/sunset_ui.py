"""Public home page while the hosted service is shutting down (see
container/sunset.py). Replaces the marketing landing page."""
from ...container import config, sunset
from .landing_ui import LANDING_CSS
from .templates import esc, masthead, page

_SUNSET_CSS = """
.sunset{max-width:720px}
.sunset .sect p,.sunset .sect li{color:var(--muted);line-height:1.65}
.sunset .sect ul{padding-left:22px;margin:0}
.sunset .sect li{margin-bottom:8px}
"""


def render_sunset() -> str:
    source = esc(config.SOURCE_URL)
    date = esc(sunset.date_text())
    if sunset.ended():
        headline = "Hired Watch has shut down. <em>The code lives on.</em>"
        lede = (f"The hosted service ended on {date}. The full source is on "
                "GitHub under the MIT license, so you can run your own copy.")
        existing = ("Job checks and AI features have stopped. For now you can "
                    "still sign in to export your data or delete your account.")
    else:
        headline = "Hired Watch is shutting down. <em>The code is yours.</em>"
        lede = (f"The hosted service runs through {date}, and new signups are "
                "closed. The full source is now on GitHub under the MIT "
                "license, so you can run your own copy.")
        existing = (f"Everything keeps working through {date}. Before then, "
                    "sign in and download your data from Settings, under "
                    "Account.")
    body = f"""
<div class="land-topwrap">
<header class="land-top">
  <a class="brand" href="/">{masthead(25)}</a>
  <span class="spacer"></span>
  <a class="navlink" href="/login">Sign in</a>
  <a class="navcta" href="{source}">View on GitHub</a>
</header>
</div>
<main class="land-wrap sunset">
  <section class="hero">
    <h1 class="rise d1">{headline}</h1>
    <p class="lede rise d2">{lede}</p>
    <div class="cta rise d3">
      <a class="btn primary" href="{source}">View on GitHub</a>
      <a class="btn" href="/login">Sign in</a>
    </div>
  </section>
  <section class="sect">
    <h2>If you have an account</h2>
    <p>{existing}</p>
  </section>
  <section class="sect">
    <h2>Run it yourself</h2>
    <p>Hired Watch checks LinkedIn and Indeed on a schedule, scores each new
      posting against criteria you write in plain language, and tailors your
      resume to the ones worth applying for. To host it you need:</p>
    <ul>
      <li>A machine that runs Docker</li>
      <li>An OpenRouter API key for the AI features</li>
      <li>An ntfy server for push notifications</li>
      <li>A Resend account for email</li>
    </ul>
  </section>
</main>
<footer class="land-foot">
  {masthead(20)}
  <span class="spacer"></span>
  <a class="fine" href="{source}">GitHub</a>
  <a class="fine" href="/terms">Terms</a>
  <a class="fine" href="/privacy">Privacy</a>
</footer>"""
    return page(
        "Hired Watch", body, LANDING_CSS + _SUNSET_CSS,
        full_title="Hired Watch is now open source",
        description=("The hosted Hired Watch service is shutting down. The AI "
                     "job-search agent is now open source and self-hostable."),
        path="/", noindex=False)
