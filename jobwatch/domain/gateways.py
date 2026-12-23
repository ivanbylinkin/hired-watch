"""Protocols for external services — signatures derived from current call
sites in scrape.py, notify.py, emails.py, credit.py, score.py, tailor.py,
llm.py/assist.py, resume_import.py. A later step wraps each existing module
behind one of these; nothing here is called yet.
"""
from pathlib import Path
from typing import Protocol

from .entities import Posting
from .values import Score


class JobSource(Protocol):
    """A job board (or a pool of several) that can be searched for postings.

    Mirrors scrape.run_search's contract: return up to results_wanted
    postings, deduping against the caller is the caller's job (JobRepo.is_seen),
    not this gateway's.
    """

    def search(self, term: str, location: str, is_remote: bool, hours_old: int,
              results_wanted: int) -> list[Posting]: ...


class ScrapeCache(Protocol):
    """The Redis-backed shared pool of already-scraped postings that
    scrape.py pools per normalized query (search_term/location/is_remote),
    so overlapping user searches reuse postings instead of re-scraping.
    """

    def candidates(self, pool_key: str) -> list[str]:
        """Prune anything past the TTL, then return remaining posting ids,
        newest first (scrape._pool_candidates)."""
        ...

    def hydrate(self, job_id: str) -> Posting | None:
        """Look up one pooled posting by id (scrape._hydrate)."""
        ...

    def add(self, pool_key: str, postings: list[Posting]) -> None:
        """Add freshly-scraped postings to the pool, each with its own TTL
        (scrape._pool_add)."""
        ...


class Notifier(Protocol):
    """Push notifications (ntfy) — notify.py's public surface."""

    def send_job_alert(self, topic: str, job: dict, fit: int, rationale: str,
                       effort: str, tailorable: bool, action_token: str = "",
                       coverable: bool = False) -> bool: ...

    def send_simple(self, topic: str, title: str, body: str,
                    click_url: str | None = None, attach_url: str | None = None,
                    attach_name: str | None = None,
                    actions: list | None = None) -> bool: ...

    # The tailor/cover "ready" notifications (jobwatch/application/
    # tailor_resume.py, generate_cover_letter.py) build attach/action links
    # for the generated pdf/docx/editor pages — kept on this gateway (rather
    # than a use case importing notify.py's URL helpers directly) so those
    # use cases only ever depend on the Notifier Protocol.

    def pdf_url(self, filename: str, action_token: str) -> str: ...
    def docx_url(self, filename: str, action_token: str) -> str: ...
    def edit_url(self, filename: str, action_token: str) -> str: ...

    def app_base_configured(self) -> bool:
        """False when APP_BASE_URL/WEBHOOK_BASE_URL isn't set — pdf_url/
        docx_url/edit_url would be unusable relative links, so callers skip
        attach/action links entirely in that case (matches notify.APP_BASE
        truthiness checks pre-restructure)."""
        ...


class EmailSender(Protocol):
    """Transactional email (Resend) — emails.py's public surface."""

    def send_confirmation(self, email: str, raw_token: str) -> bool: ...
    def send_password_reset(self, email: str, raw_token: str) -> bool: ...

    def send_already_registered(self, email: str) -> bool:
        """Sent on signup with an existing email, instead of revealing the
        account via a different response."""
        ...

    def send_waitlist_invite(self, email: str, link: str) -> bool:
        """Sent when an admin invites a waitlisted address: `link` is the
        full signup URL carrying the one-time invite token that bypasses
        the beta user cap."""
        ...

    def send_waitlist_nudge(self, email: str, link: str) -> bool:
        """Reminder sent to an invited address that never signed up
        (application/send_engagement_nudges.py). `link` carries a freshly
        rotated one-time invite token — the original one from
        send_waitlist_invite is no longer valid by the time this fires."""
        ...

    def preview_waitlist_nudge(self, email: str, link: str) -> tuple[str, str, str]:
        """Render (subject, html, text) for send_waitlist_nudge WITHOUT
        sending — the /admin panel's "Preview" link (application/
        preview_engagement_nudge.py). Pass a placeholder link; previewing
        must never mint a real token (that would silently invalidate
        whatever invite link was already emailed to this address)."""
        ...

    def send_digest(self, email: str, display_name: str, jobs: list[dict],
                    dashboard_url: str) -> bool:
        """The daily digest of new job matches (application/
        send_daily_digests.py). Each entry in `jobs` carries at least
        title/company/location/url/score; the implementation renders one
        row per job plus a dashboard link footer. Never called with an
        empty list — an empty scan sends nothing at all."""
        ...

    def send_announcement(self, email: str, display_name: str, subject: str,
                          heading: str, paragraphs: list[str],
                          cta_label: str = "", cta_url: str = "") -> bool:
        """A one-off product announcement (e.g. the end-of-beta notice).
        `paragraphs` are plain text; an optional CTA button links to cta_url.
        See application/notify_all_users.py."""
        ...

    def preview_announcement(self, display_name: str, subject: str,
                             heading: str, paragraphs: list[str],
                             cta_label: str = "", cta_url: str = "") -> tuple[str, str, str]:
        """Render (subject, html, text) for send_announcement WITHOUT
        sending — the /admin panel's "Preview" link for an onboarding nudge
        (application/preview_engagement_nudge.py; send_announcement is also
        the onboarding-nudge transport, see send_engagement_nudges.py). No
        `email` param — rendering never needs the recipient address."""
        ...

    def send_weekly_signups(self, admin_email: str, new_users: list[dict],
                            new_waitlist: list[dict], new_feedback: list[dict],
                            dashboard_url: str) -> bool:
        """Weekly operator summary of new beta signups and feedback
        (application/send_weekly_signup_digest.py). `new_users` rows carry
        at least email/display_name/created_at; `new_waitlist` rows carry
        email/created_at; `new_feedback` rows carry
        message/email/user_id/page_path/created_at. May be called with all
        three lists empty only in tests — the use case itself skips sending
        when there's nothing new."""
        ...


class _HttpResponseLike(Protocol):
    """The one attribute credit.is_exhausted reads off a response object.
    Structural, not `requests.Response`, so this module stays stdlib-only —
    the real adapter passes an actual requests.Response, which satisfies
    this structurally."""
    status_code: int


class CreditManager(Protocol):
    """Per-user OpenRouter credit caps — credit.py's public surface."""

    def resolve_key(self, user_id: str) -> str:
        """The EVAL-workload API key a scoring call for this user should
        authenticate with, provisioning a per-user key on first use if the
        feature is on."""
        ...

    def resolve_premium_key(self, user_id: str) -> str:
        """The EXTRAS-workload API key (tailoring/cover/assist/import) — a
        second per-user key with its own cap, kept separate from the eval key
        so exhausting one never blocks the other."""
        ...

    def is_exhausted(self, resp: _HttpResponseLike) -> bool:
        """True if this response means the calling key just hit its credit
        limit (a 402)."""
        ...

    def delete_key(self, key_hash: str) -> None:
        """Delete a user's per-user OpenRouter key on the provider side
        (account deletion's external cleanup). No-op when the credit-cap
        feature is disabled or key_hash is empty; may raise on a real
        network/API failure — callers (DeleteAccount) wrap this in their
        own best-effort try/except, same as the two BillingGateway teardown
        calls, since a provider outage must never block the rest of the
        account deletion."""
        ...

    def key_info(self, key_hash: str) -> dict | None:
        """Month-to-date {"usage": float, "limit": float} for a user's
        capped OpenRouter key — the admin panel's spend column
        (application/list_users_admin.py). None when the credit-cap feature
        is disabled, key_hash is empty, the key is disabled/gone, or the
        lookup fails for any reason (never raises — a spend lookup must
        never break the admin page). Implementations are expected to cache
        this briefly (infrastructure state) since it's called once per
        listed user on every admin page load."""
        ...


class DocumentStore(Protocol):
    """Durable home for tailored resume/cover-letter files. The renderers
    (infrastructure/tailoring.py, cover_letters.py) always write to a local
    working dir — config.TAILOR_OUTPUT_DIR — because pandoc/weasyprint need
    real filesystem paths; this gateway syncs that dir to/from the backing
    store so the files survive a host/volume migration.

    LocalDocumentStore treats TAILOR_OUTPUT_DIR itself as the durable store
    (sync/ensure are no-ops); R2DocumentStore uploads to object storage and
    pulls back on demand. Single-writer assumption: with more than one web
    replica, ensure_local can serve a stale local copy after another replica
    rerenders — fine for the current single-web-container deployment."""

    def sync_from_local(self, filename: str) -> None:
        """After a render, push every local file sharing `filename`'s stub
        (.md/.html/.pdf/.docx) to the backing store. No-op for the local
        backend — the files are already in their durable location."""
        ...

    def ensure_local(self, filename: str) -> bool:
        """Make `filename` available at TAILOR_OUTPUT_DIR/filename, fetching
        it from the backing store if it isn't already on disk. Returns False
        when the file exists in neither place. No-op-true for the local
        backend when the file is present."""
        ...

    def delete(self, filename: str) -> None:
        """Best-effort: delete every file sharing `filename`'s stub across
        the extensions tailoring.py's tailor_resume/cover_letters write
        (.md source, .html pandoc intermediate, .pdf, .docx), from both the
        local dir and the backing store. Missing files are not an error."""
        ...


class ScoringLLM(Protocol):
    """Job-relevance scoring — score.score_job's surface."""

    def score_job(self, criteria: str, effort_prompt: str, job: dict,
                 resume_md: str = "", user_id: str = "") -> Score: ...


class SearchRunner(Protocol):
    """One user's search against the job boards — scrape.run_search's exact
    current surface (pool-first, per-user is_seen filter, fresh-scrape
    fallback via jobspy). It's really an orchestrator over JobSource +
    ScrapeCache + JobRepo.is_seen, not a single external service the way the
    other gateways here are — modeled as a gateway anyway for now since
    scrape.py itself isn't being split into JobSource/ScrapeCache call sites
    in this step; a later step can promote it to a real use case composed of
    the finer-grained protocols above."""

    def run_search(self, profile_name: str, search: dict, user_id: str) -> list[dict]: ...


class TailoringLLM(Protocol):
    """Resume tailoring generation — tailor.py's backend-dispatch surface
    (tailor._generate, called for both the initial draft and the one-shot
    length-overrun revision)."""

    def generate(self, job: dict, resume_text: str, max_pages: int, user_id: str,
                revision_note: str = "") -> tuple[str | None, str]:
        """Return (markdown, error_summary); markdown is None on failure."""
        ...


class CoverLetterLLM(Protocol):
    """Cover-letter generation — cover.py's backend-dispatch surface
    (cover._generate). Mirrors TailoringLLM.generate minus the page-budget
    parameter — cover letters always target one page. `cover_context` is the
    user's free-text personal background (Settings › Background), the source of
    the letter's voice and any personal detail beyond the resume."""

    def generate(self, job: dict, resume_text: str, user_id: str,
                revision_note: str = "", cover_context: str = "") -> tuple[str | None, str]:
        """Return (markdown, error_summary); markdown is None on failure."""
        ...

    def write_cover_letter(self, job: dict, resume_md: str, user_id: str = "",
                           cover_context: str = "") -> tuple:
        """Generate + render; return (pdf_path, docx_path, summary)."""
        ...


class AssistLLM(Protocol):
    """LLM-assisted onboarding — assist.py's public surface (rewriting rough
    criteria/resume text, or drafting them from an interview)."""

    def improve_criteria(self, rough: str, user_id: str = "") -> str: ...

    def interview_to_profile(self, answers: dict[str, str],
                             user_id: str = "") -> tuple[str, str]:
        """Return (criteria, effort_prompt)."""
        ...

    def improve_resume(self, md: str, user_id: str = "") -> str: ...
    def interview_to_resume(self, answers: dict[str, str], user_id: str = "") -> str: ...

    def interview_to_searches(self, answers: dict[str, str],
                              user_id: str = "") -> list[dict]:
        """Turn a plain-language interview into a short list of job-board
        search rows ({search_term, location, is_remote, results_wanted,
        hours_old}), for users unsure what to type into the search fields."""
        ...


class LocationSearch(Protocol):
    """Place-name autocomplete for the search-location field (Photon/OSM)."""

    def search(self, query: str) -> list[str]:
        """Board-friendly location strings for a partial query (e.g.
        "aus" -> ["Austin, TX", ...]). Best-effort: returns [] on any
        network/parse failure or when the feature is disabled, so callers
        fall back to a static list rather than surfacing an error."""
        ...


class ResumeConverter(Protocol):
    """Uploaded resume file -> Markdown — resume_import.py's public surface."""

    def extract_text(self, filename: str, data: bytes) -> str:
        """Raw text from a PDF/DOCX upload; raises on unreadable/oversized
        input (resume_import.ImportError_ today)."""
        ...

    def to_markdown(self, text: str, user_id: str = "") -> tuple[str, str]:
        """Return (markdown, note); falls back to the raw text (with a note)
        if the LLM cleanup step fails."""
        ...


class BillingGateway(Protocol):
    """Stripe billing — Checkout session creation (card entry only),
    on-site subscription changes, webhook signature verification, and the
    two subscription/customer teardown operations account deletion needs.

    Stripe handles *payment methods* only: Checkout collects the card for
    the initial subscribe; every subsequent plan change (upgrade/downgrade
    between tiers, cancel) is driven from our own UI via these methods, not
    the Stripe-hosted Billing Portal (removed).

    parse_event is the one method that can raise: a bad signature is a
    domain.errors.InvalidInput (the webhook route maps that to 400 so
    Stripe knows the delivery itself was rejected, not just mishandled).
    """

    def checkout_url(self, user_id: str, email: str,
                     customer_id: str | None, tier: str,
                     with_trial: bool = True) -> str:
        """Create a Checkout Session (mode=subscription, the price for the
        requested `tier` (basic/premium), client_reference_id=user_id) and
        return its hosted URL. Reuses customer_id when the user already has a
        Stripe customer (e.g. a lapsed subscriber re-subscribing).

        `with_trial` attaches trial_period_days=TRIAL_DAYS; the caller passes
        False for an account that has already consumed a trial, so a
        re-subscribe doesn't mint a second one (see StartCheckout)."""
        ...

    def change_subscription_tier(self, subscription_id: str,
                                 new_price_id: str) -> None:
        """Swap the subscription's single item to `new_price_id` immediately,
        prorating the difference — used for upgrades. The resulting
        customer.subscription.updated webhook re-syncs the tier."""
        ...

    def schedule_tier_change(self, subscription_id: str,
                             new_price_id: str) -> None:
        """Schedule a switch to `new_price_id` at the next billing cycle
        (no proration) — used for downgrades. Stripe owns the timing (a
        subscription schedule); the switch surfaces as a
        customer.subscription.updated webhook when the new period starts."""
        ...

    def clear_pending_change(self, subscription_id: str) -> None:
        """Undo a not-yet-applied deferred change: release a downgrade
        schedule and/or un-cancel a cancel_at_period_end. Idempotent."""
        ...

    def parse_event(self, payload: bytes, sig_header: str) -> dict:
        """Signature-verified webhook event as a plain dict. Raises
        domain.errors.InvalidInput if the signature doesn't check out."""
        ...

    def cancel_subscription(self, subscription_id: str,
                            at_period_end: bool = True) -> None:
        """Cancel the subscription. at_period_end=True (the on-site
        "cancel / downgrade to Free" action) leaves access until the paid
        period ends; False cancels immediately (account deletion)."""
        ...

    def delete_customer(self, customer_id: str) -> None: ...


class EmailPolicy(Protocol):
    """Disposable-email-domain blocklist, consulted at signup and waitlist
    join when SIGNUP_MODE=open (household/invite-mode deployments skip it
    entirely — see container.wiring, which passes None as the email_policy
    dependency in that case, matching today's behavior + tests)."""

    def is_disposable(self, domain: str) -> bool:
        """True if `domain` (lowercased, no leading '@') is a known
        disposable/throwaway-email provider."""
        ...


class DocumentRenderer(Protocol):
    """Markdown -> PDF/DOCX rendering — tailor.py's pandoc/weasyprint calls.
    Higher-level orchestration (tailor.tailor_resume's page-budget retry,
    rerender's atomic swap) is use-case logic, not part of this gateway."""

    def render_pdf(self, md_path: Path, pdf_path: Path,
                  css_name: str = "resume.css",
                  font_scale: float = 1.0) -> bool: ...

    def render_docx(self, md_path: Path, docx_path: Path) -> bool: ...
