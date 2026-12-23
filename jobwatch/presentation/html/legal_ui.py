"""Terms of Service + Privacy Policy — the two public, unauthenticated pages
at /terms and /privacy (presentation/http/public_routes.py). Same editorial-
dark shell as every other page (templates.page), a plain long-form article
layout rather than the landing page's marketing sections.

Content is real production-quality copy describing how THIS instance
actually runs — not what the codebase can be configured to do. The
subprocessor list and feature descriptions reflect the live prod config as
of the last-updated date: AI routed exclusively through OpenRouter
(scoring, tailoring, and assist — the Anthropic direct backend the code
also supports is NOT used here), Cloudflare R2 for document storage,
Cloudflare Turnstile on signup/recovery, Sentry error monitoring, Photon
location autocomplete, a self-hosted ntfy relay, and LinkedIn + Indeed +
Adzuna as job sources — all ON. Billing is a free public beta (Stripe wired
but nobody charged yet). If any of those change in prod, this copy must be
updated to match. The four operator-specific values are also filled in:
operating entity (Kat and Tree Technologies LLC), privacy/support contact
(contact@katandtree.com), governing law (the State of Washington), and
hosting provider (Hetzner).
"""
from ...container import config, sunset
from .templates import esc, page

LEGAL_CSS = """
.legal{max-width:720px;margin:0 auto;padding:56px 24px 100px}
.legal .back{font-family:var(--mono);font-size:11px;letter-spacing:.14em;
  text-transform:uppercase;color:var(--muted)}
.legal h1{font-size:34px;margin:22px 0 6px}
.legal .updated{font-family:var(--mono);font-size:12px;color:var(--faint);
  margin:0 0 40px}
.legal h2{font-size:20px;margin:40px 0 12px;padding-top:22px;
  border-top:1px solid var(--rule)}
.legal h2:first-of-type{border-top:none;padding-top:0}
.legal p{color:var(--muted);line-height:1.7;margin:0 0 14px}
.legal ul{color:var(--muted);line-height:1.7;margin:0 0 14px;padding-left:22px}
.legal li{margin:0 0 6px}
.legal strong{color:var(--text);font-weight:600}
"""

LAST_UPDATED = "2026-07-21"


_SUNSET_UPDATED = "2026-12-23"


def _sunset_notice() -> str:
    if not sunset.closing():
        return ""
    return f"""
<h2>Service shutdown</h2>
<p>The last day of the hosted Service is {esc(sunset.date_text())}. New signups
are closed, and no paid plans will be introduced. Where this notice differs
from the text below, this notice applies. You can export your data or delete
your account from Settings. We will delete remaining accounts and their data
within 30 days after the last day. The software itself is available as
<a href="{esc(config.SOURCE_URL)}">open source</a>; copies run by other people
are not operated by us and are not covered by this page.</p>"""


def _shell(title: str, body: str, *, path: str, description: str) -> str:
    html = f"""
<div class="legal">
  <a class="back" href="/">&larr; Hired Watch</a>
  <h1 class="rise">{esc(title)}</h1>
  <p class="updated rise">Last updated {esc(_SUNSET_UPDATED if sunset.closing() else LAST_UPDATED)}</p>
  {_sunset_notice()}
  {body}
</div>"""
    return page(title, html, LEGAL_CSS, description=description, path=path,
               noindex=False)


def render_terms() -> str:
    body = """
<p>These Terms of Service ("Terms") govern access to and use of Hired Watch
(the "Service"), an automated job-search agent that watches job boards,
scores postings against your stated criteria using AI, sends you
notifications, and can generate tailored resume/cover-letter documents on
request. The Service is operated by
Kat and Tree Technologies LLC ("we", "us", "our"). By
creating an account or otherwise using the Service, you agree to these
Terms. If you don't agree, don't use the Service.</p>

<h2>1. What the Service does</h2>
<p>You configure search terms, a location/remote preference, and a written
description of what you're looking for. On a recurring schedule, the
Service retrieves publicly listed job postings matching your searches,
uses a third-party AI model to score how well each posting fits your stated
criteria, and — if a posting scores above your threshold — sends you a push
notification. On request, the Service can also use an AI model to produce a
version of your saved resume (and, optionally, a cover letter) tailored to
a specific posting, rendered as a PDF and DOCX file you can download, edit,
and re-export.</p>
<p><strong>The Service never applies to a job on your behalf.</strong> It
does not submit applications, message employers or recruiters, or take any
action beyond preparing documents and links for you to use manually.
Anything you do with a tailored document, or whether you apply at all, is
entirely your decision and your responsibility.</p>

<h2>2. Accounts</h2>
<p>You must provide a valid email address and keep your password
confidential. You're responsible for all activity under your account. Tell
us at contact@katandtree.com immediately if you
suspect unauthorized access. You must be old enough to form a binding
contract in your jurisdiction to create an account.</p>

<h2>3. Subscription and billing</h2>
<p>The Service is currently offered as a <strong>free public beta</strong>:
it costs nothing to use, no payment method is required, and we are not
charging anyone during this period.</p>
<p>When the beta ends, the Service will move to a paid subscription billed
through Stripe. We will post notice on this page and in the app before that
happens, and no existing account will be charged without first choosing a
paid plan. At that point the following terms apply: a subscription may
include a free trial period; if you don't cancel before a trial ends, your
payment method will be charged automatically for the first billing period
and each renewal thereafter until you cancel; you can manage or cancel at
any time from the billing portal linked in Settings; cancelling stops
future charges but does not retroactively refund amounts already charged,
except as required by law or stated otherwise at checkout; and if a payment
fails, access to search/scoring/tailoring features may be suspended until
it's resolved. In all cases, your account and its data are not deleted for
a lapsed or absent subscription — only account deletion (Section 8) removes
your data.</p>

<h2>4. Acceptable use</h2>
<p>You agree not to:</p>
<ul>
<li>Use the Service to circumvent a job board's terms of service, scrape
at a volume or manner designed to evade rate limits, or resell access to
scraped listings;</li>
<li>Attempt to submit job applications, contact employers, or interact
with any third-party site through automation built on top of this
Service;</li>
<li>Feed the scoring or tailoring AI features content designed to
manipulate their output (for example, instructions embedded in a resume or
job description intended to make the model ignore its task) or otherwise
attempt to abuse, overload, or reverse-engineer the underlying AI
providers;</li>
<li>Share your account, your notification topic, or your session with
anyone else;</li>
<li>Use the Service for any unlawful purpose or in a way that infringes
another person's rights.</li>
</ul>
<p>We may suspend or terminate accounts that violate this section.</p>

<h2>5. Your content</h2>
<p>You retain ownership of the resume content, criteria, and any other
material you submit ("Your Content"). You grant us a limited license to
process Your Content — including sending it to the third-party AI
providers described in our <a href="/privacy">Privacy Policy</a> — solely
to operate the Service for you. You represent that Your Content is yours
to submit and doesn't infringe anyone else's rights.</p>

<h2>6. Job posting data and AI-generated output</h2>
<p>Job postings are collected from public listings on third-party job
boards. We don't control, verify, or guarantee the accuracy, completeness,
or continued availability of any posting, and a posting appearing in your
ledger is not an endorsement or guarantee that the job, company, or listed
compensation is genuine. Scores, rationales, tailored resumes, and cover
letters are generated by AI models and may be inaccurate, incomplete, or
simply wrong — they are a drafting aid, not professional advice, and you
are solely responsible for reviewing any generated document before using
it and for any decision you make based on a score or rationale.</p>

<h2>7. Third-party services</h2>
<p>Providing the Service means we send data to certain subprocessors,
described in detail in our <a href="/privacy">Privacy Policy</a>. We
aren't responsible for the acts or omissions of those third parties beyond
our obligations under applicable law.</p>

<h2>8. Termination and account deletion</h2>
<p>You can delete your account at any time from Settings — this
permanently removes your account row, profile, saved resume and criteria,
job history, tailored documents (both the database records and the files
themselves), usage records, and cancels/deletes any associated Stripe
subscription and customer record and per-user AI provider key. Deletion is
immediate and cannot be undone; export your data first (also available
from Settings) if you want a copy. We may suspend or terminate your access
for a material breach of these Terms.</p>

<h2>9. Disclaimers</h2>
<p>The Service is provided "as is" and "as available," without warranties
of any kind, express or implied, including merchantability, fitness for a
particular purpose, and non-infringement. We don't warrant that the
Service will be uninterrupted, error-free, or that any job posting, score,
or AI-generated document will be accurate.</p>

<h2>10. Limitation of liability</h2>
<p>To the maximum extent permitted by law, we won't be liable for any
indirect, incidental, special, consequential, or punitive damages, or any
loss of profits, opportunities, or data, arising from your use of the
Service, even if advised of the possibility. Our total liability for any
claim relating to the Service won't exceed the amount you paid us in the
twelve months before the claim arose.</p>

<h2>11. Governing law</h2>
<p>These Terms are governed by the laws of
the State of Washington, without regard to
conflict-of-law principles.</p>

<h2>12. Changes to these Terms</h2>
<p>We may update these Terms from time to time. If we make a material
change, we'll post the updated Terms here with a new "Last updated" date;
continued use of the Service after that constitutes acceptance.</p>

<h2>13. Contact</h2>
<p>Questions about these Terms: contact@katandtree.com.</p>
"""
    return _shell(
        "Terms of Service", body, path="/terms",
        description="Hired Watch's Terms of Service — what the automated "
                    "job-search agent does, billing, acceptable use, and "
                    "account deletion.")


def render_privacy() -> str:
    body = """
<p>This Privacy Policy explains what personal data Hired Watch (the
"Service", operated by Kat and Tree Technologies LLC)
collects, why, who it's shared with, and the choices you have about it.</p>

<h2>1. Data we collect</h2>
<ul>
<li><strong>Account data</strong> — your email address and a password
hash (argon2id — we never store or can recover your actual password),
display name, and account status/timestamps (confirmed, plan, trial/period
dates, ToS-acceptance timestamp).</li>
<li><strong>Resume and search criteria</strong> — the resume content you
save (in Markdown), your written scoring criteria and effort-level
preferences, and your configured searches (terms, location, remote
preference).</li>
<li><strong>Job posting data</strong> — postings scraped from public job
board listings matching your searches (title, company, location, salary
text if listed, description, posting date, source URL) plus the AI-
generated score and rationale for each, and the status/output of any
tailored resume or cover letter you request for a posting.</li>
<li><strong>Usage and technical data</strong> — daily per-feature usage
counters (used only to enforce fair-use limits), notification delivery
status, and standard server logs (IP address, timestamps, request paths)
kept for operational and security purposes.</li>
<li><strong>Billing data</strong> — handled by Stripe (see subprocessors
below); we store only the Stripe customer/subscription identifiers and
plan status, never your card details.</li>
</ul>

<h2>2. How we use it</h2>
<ul>
<li>To retrieve job postings matching your searches and check whether
you've already seen each one &mdash; which means sending your search terms
and location to the job sources we query (LinkedIn, Indeed, and Adzuna);</li>
<li>To send your resume content and/or criteria to an AI model so it can
score a posting's fit and, on request, generate a tailored resume or cover
letter;</li>
<li>To deliver push notifications for postings that score above your
threshold, and transactional emails (confirmation, password reset,
billing);</li>
<li>To process subscription payments and enforce fair-use limits on
AI-backed features;</li>
<li>To operate, secure, and improve the Service, and to comply with legal
obligations.</li>
</ul>
<p>We do not sell your personal data, and we do not use your resume or
criteria to train any AI model.</p>

<h2>3. Subprocessors</h2>
<p>Operating the Service means certain data is sent to these third-party
providers, each acting as a data processor on our behalf:</p>
<ul>
<li><strong>Stripe</strong> — payment processing and subscription
management. Stripe receives your billing details directly; we never see
or store your card number.</li>
<li><strong>Resend</strong> — delivery of transactional emails (account
confirmation, password reset). Resend receives your email address and the
content of those messages.</li>
<li><strong>OpenRouter</strong> — routes all of our AI requests (job
scoring, resume/cover-letter tailoring, and the resume-assist features) to
third-party model providers. Our OpenRouter account is configured for
<strong>zero-data-retention (ZDR) endpoints only</strong> — OpenRouter and
its underlying model providers do not retain the content of these requests
after generating a response. OpenRouter receives the job posting text and,
depending on the feature, your resume content and criteria, for the single
request being served.</li>
<li><strong>ntfy</strong> — a self-hosted push-notification relay
(operated by us, not a third party) that delivers job-match alerts to your
phone or desktop. Notifications include the job title, company, score, and
a link to the posting.</li>
<li><strong>Cloudflare</strong> — used in two roles. (a) <strong>R2 object
storage</strong>: your tailored resume and cover-letter files (and their
PDF/DOCX renders) are stored in Cloudflare R2 rather than on our own server,
and are deleted from R2 when you delete your account. (b)
<strong>Turnstile</strong>: a bot-protection check shown on the signup and
password-recovery forms &mdash; Cloudflare receives your IP address and runs
a small script in your browser to tell humans from bots.</li>
<li><strong>Sentry</strong> — our error monitoring. Sentry receives
diagnostic data about application errors (stack traces and request context
such as the URL, which may incidentally include identifiers) so we can find
and fix crashes. It is not used for analytics or advertising.</li>
<li><strong>Photon (by komoot)</strong> — powers the search-location
autocomplete: the text you type into the location field is sent to Photon to
suggest matching places. No account identifiers are attached.</li>
<li><strong>Adzuna</strong> — one of our job-listing sources. Your search
terms and location are sent to Adzuna's API to retrieve matching public
postings; no personal identifiers beyond those search parameters are
shared.</li>
<li><strong>Hosting provider</strong> — Hetzner
hosts the application server and database that store everything described
above.</li>
</ul>

<h2>4. Data retention</h2>
<p>We keep your account data for as long as your account exists. Deleting
your account (Settings → Danger zone) immediately and permanently removes:
your account record, profile (resume, criteria, searches), job history and
scores, tailored resume/cover-letter records and the underlying files
(including the copies held in Cloudflare R2), usage records, and any
pending waitlist entry — and best-effort cancels
your Stripe subscription, deletes your Stripe customer record, and revokes
your per-user AI provider key. This cannot be undone. If you'd like a copy
of your data before deleting your account (or at any other time), use the
export option in Settings, limited to a small number of exports per day.</p>

<h2>5. Your rights</h2>
<p>Depending on where you live, you may have rights to access, correct,
export, or delete your personal data, and to object to or restrict certain
processing. You can exercise most of these directly: edit your profile/
resume any time in Settings, export your data, or delete your account
outright. For anything else, contact
contact@katandtree.com.</p>

<h2>6. Cookies</h2>
<p>We use a single essential cookie to keep you signed in (an httponly,
secure session cookie). The Cloudflare Turnstile bot-protection check on our
signup and password-recovery forms may set its own functional cookies. We
use no advertising or cross-site tracking cookies.</p>

<h2>7. Security</h2>
<p>Passwords are hashed with argon2id and never stored or logged in plain
text. Data in transit is encrypted (TLS). No method of storage or
transmission is 100% secure, but we take reasonable measures appropriate
to the sensitivity of the data described above.</p>

<h2>8. International data transfers</h2>
<p>Some subprocessors listed above may process data in a country other
than your own. Where required, we rely on those providers' standard
safeguards for cross-border transfers.</p>

<h2>9. Children's privacy</h2>
<p>The Service is not directed at children and is not intended for anyone
under the age required to hold a job in their jurisdiction. We don't
knowingly collect data from children.</p>

<h2>10. Changes to this policy</h2>
<p>We may update this Privacy Policy from time to time. Material changes
will be posted here with a new "Last updated" date.</p>

<h2>11. Contact</h2>
<p>Questions about this policy or your data:
contact@katandtree.com. Governing law for any
dispute: the State of Washington.</p>
"""
    return _shell(
        "Privacy Policy", body, path="/privacy",
        description="Hired Watch's Privacy Policy — what data we collect, "
                    "the AI/payment/notification subprocessors we use, and "
                    "how to export or delete your data.")
