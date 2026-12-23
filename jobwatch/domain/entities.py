"""Dataclasses mirroring the SQLite schema rows (db.py SCHEMA).

Field names match column names; types follow the storage type, not the
"nicest" Python type — INTEGER columns (including boolean-ish flags like
is_active/remote/notified) stay `int`, not `bool`, so a repo implementation
can round-trip a row without lossy conversion. Timestamp columns stay `str`
(db.py stores them as sqlite ISO-ish text via datetime('now')) rather than
`datetime`, to avoid parsing/formatting drift versus the current code until
a later step decides that's worth doing.

Not frozen: later use cases build these up field-by-field (e.g. a job row
gets its score/rationale/effort filled in after scoring) the same way the
current dict-based code does.
"""
import json
from dataclasses import dataclass

from .values import Score


@dataclass
class Search:
    """One entry of profiles.searches_json — a single scrape query.

    Field set and defaults verified against app.SearchSpec (the API schema
    that produces these) and scrape.run_search/_scrape_uncached (the
    consumers): search_term is required, the rest fall back the same way
    scrape.py does when a stored entry predates a field being added.
    """
    search_term: str
    location: str = ""
    is_remote: bool = False
    results_wanted: int = 20
    hours_old: int = 72


@dataclass
class Posting:
    """A normalized scraped-job dict, as produced by scrape._scrape_uncached
    before jobwatch.db.insert_job stores it. This is what a JobSource gateway
    returns — one entry per posting, not yet attached to any user.

    `profile` carries the search's display name through scrape's Redis pool
    for logging only; it is not a jobs-table column and is dropped on insert.
    `description` is pre-capped to 12000 chars by the scraper for scoring-
    token sanity — this entity does not re-cap it.
    """
    id: str
    profile: str
    site: str
    title: str
    company: str
    location: str
    remote: int
    url: str
    salary_text: str | None
    date_posted: str | None
    description: str


@dataclass
class User:
    """A jobwatch account row (users table)."""
    id: str
    email: str
    password_hash: str
    display_name: str = ""
    created_at: str | None = None
    email_confirmed_at: str | None = None  # None = unconfirmed
    ntfy_topic: str = ""
    action_token: str = ""
    is_active: int = 1
    openrouter_key: str | None = None          # the cheap EVAL-workload key
    openrouter_key_hash: str | None = None
    openrouter_premium_key: str | None = None   # the EXTRAS key (tailor/cover/assist)
    openrouter_premium_key_hash: str | None = None
    is_admin: int = 0
    stripe_customer_id: str | None = None
    stripe_subscription_id: str | None = None
    plan: str = "none"  # none|trialing|active|past_due|canceled|comped
    tier: str = "free"  # free|basic|premium — which paid product the sub is for
    trial_ends_at: str | None = None
    current_period_end: str | None = None
    # A paid tier (or 'free') the user has scheduled to switch to at the next
    # billing cycle — a deferred downgrade/cancel that hasn't landed yet. None
    # = no pending change. Display-only mirror of the Stripe subscription
    # schedule / cancel_at_period_end; the effective date is
    # current_period_end. See application/change_plan.py + revert_change.py.
    pending_tier: str | None = None
    tos_accepted_at: str | None = None
    # 1 once this account has ever consumed a free trial. Set from the Stripe
    # webhook the first time a trialing subscription (or a trial_end date) is
    # observed, and read by StartCheckout to create any *re-subscribe* Checkout
    # without a trial — a canceled/downgraded trialer isn't eligible for a
    # second free trial. See application/start_checkout.py + handle_stripe_event.py.
    trial_used: int = 0
    # Admin-set override of the monthly evaluate cap (limits["score_month"]).
    # None = use the tier default. Applied in application/get_entitlement.py's
    # _resolve, on top of the tier (or beta-Premium) limits. See
    # application/set_score_limit.py.
    score_month_override: int | None = None


@dataclass
class Session:
    """A live cookie-session row (sessions table)."""
    token_hash: str
    user_id: str
    expires_at: str
    created_at: str | None = None


@dataclass
class EmailToken:
    """A single-use confirm/reset token row (email_tokens table)."""
    token_hash: str
    user_id: str
    purpose: str  # 'confirm' | 'reset'
    expires_at: str
    created_at: str | None = None
    used_at: str | None = None


@dataclass
class Profile:
    """A user's search/scoring/tailoring settings (profiles table, one per user).

    `searches_json` is the raw stored column; use `searches()` to get the
    parsed list[Search], mirroring how db.get_profile pops searches_json and
    replaces it with a parsed "searches" key on the dict it returns.

    email/display_name/ntfy_topic/action_token are NOT profiles-table
    columns — they come from the users-table JOIN in
    ProfileRepo.list_pollable_profiles (mirroring db.list_pollable_profiles's
    SELECT). They default empty because get_profile's plain
    `SELECT * FROM profiles` never populates them; only the poll use cases
    (which only ever see profiles from list_pollable_profiles) rely on them
    being filled in, for the notification's ntfy topic/action links and the
    "who" name in log lines.
    """
    user_id: str
    notify_threshold: int = 70
    criteria: str = ""
    effort_prompt: str = ""
    tailor_resume: int = 1
    cover_letter: int = 0
    score_with_resume: int = 0
    max_resume_pages: int = 1
    resume_md: str = ""
    # Free-text personal background the user writes once (Settings › Background);
    # the source of a cover letter's voice and any personal detail beyond the
    # resume. See infrastructure/cover_letters.py.
    cover_context: str = ""
    searches_json: str = "[]"
    active: int = 1
    # Naive-local ISO of when scheduled polling resumes; None = not skipping.
    # While now < poll_skip_until the user is dropped from cycles — see
    # domain/poll_skip.py.
    poll_skip_until: str | None = None
    scrape_cursor: int = 0
    # ISO-8601 UTC of the last completed poll; None = never polled (always
    # due). Drives per-user cadence — see domain/poll_schedule.py.
    last_poll_at: str | None = None
    # None = never confirmed; set to now whenever /api/ntfy/test succeeds.
    # The daily digest's "auto" mode emails only users who never verified.
    ntfy_verified_at: str | None = None
    # Daily email digest: None = auto (email iff ntfy never verified),
    # 1 = always send, 0 = never send. See application/send_daily_digests.py.
    email_digest: int | None = None
    updated_at: str | None = None
    email: str = ""
    display_name: str = ""
    ntfy_topic: str = ""
    action_token: str = ""

    def searches(self) -> list[Search]:
        """Parse searches_json the way db.get_profile/list_pollable_profiles do."""
        return [Search(**s) for s in json.loads(self.searches_json or "[]")]


@dataclass
class Job:
    """A scraped job attached to one user (jobs table; PK is user_id+id)."""
    user_id: str
    id: str  # "{site}:{site_job_id_or_url_hash}"
    site: str | None = None
    title: str | None = None
    company: str | None = None
    location: str | None = None
    remote: int | None = None
    url: str | None = None
    salary_text: str | None = None
    description: str | None = None
    first_seen: str | None = None
    score: int | None = None  # 0-100, None=unscored, -1=failed
    rationale: str | None = None
    notified: int = 0
    tailor_status: str | None = None  # None | requested | done | failed
    tailor_file: str | None = None
    tailor_docx_file: str | None = None
    cover_status: str | None = None  # None | requested | done | failed
    cover_file: str | None = None
    cover_docx_file: str | None = None
    effort: str | None = None
    date_posted: str | None = None
    fingerprint: str | None = None  # sha1(company|title|city) — see domain.fingerprint

    def apply_score(self, s: Score) -> None:
        """Copy a Score result onto this job, as db.set_score persists it."""
        self.score, self.rationale, self.effort = s.fit_pct, s.rationale, s.effort


@dataclass
class UsageRecord:
    """One (user, day, kind) daily quota counter (usage table)."""
    user_id: str
    day: str
    kind: str  # 'tailor' | 'upload' | 'score'
    count: int = 0


@dataclass
class TailorHistoryEntry:
    """One generated resume/cover-letter artifact (tailor_history table)."""
    user_id: str
    job_id: str
    filename: str
    docx_filename: str | None = None
    kind: str = "resume"  # 'resume' | 'cover'
    id: int | None = None  # None until INSERT assigns the autoincrement id
    created_at: str | None = None


@dataclass
class WaitlistEntry:
    """A public-beta waitlist signup (waitlist table), collected once the
    beta user cap is reached; invited entries get a one-time signup token
    that bypasses the cap."""
    email: str
    created_at: str | None = None
    invited_at: str | None = None  # None = not yet invited
    invite_token_hash: str | None = None


@dataclass
class FeedbackEntry:
    """A beta-feedback submission (feedback table) from the site-wide
    feedback widget (presentation/html/templates.py's page() shell, POST
    /api/feedback). Anonymous submissions are allowed — user_id/email are
    both optional."""
    message: str
    user_id: str | None = None
    email: str | None = None
    page_path: str | None = None  # path the widget was opened from
    created_at: str | None = None
    id: int | None = None  # None until INSERT assigns the autoincrement id
