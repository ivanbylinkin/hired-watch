"""Composition root: builds every real repo/gateway adapter and wires them
into use-case singletons. This is the one file a human reads to see the
whole object graph.

Simple module-level construction — no DI framework, no lazy factories.
app.py (and presentation/http/_auth.py, _poll_guard.py) import this module
and call e.g. `wiring.sign_up.execute(cmd)`. Nothing outside container/ and
app.py should reach into jobwatch.infrastructure directly — that's the
whole point of this module existing.
"""
import logging

from .. import application
from ..infrastructure.adzuna_source import AdzunaSource
from ..infrastructure.assist_llm import AssistLLMService
from ..infrastructure.cover_letters import CoverLetterLLMService
from ..infrastructure.email_policy import DisposableEmailPolicy
from ..infrastructure import job_url_fetch
from ..infrastructure.file_store import build_document_store
from ..infrastructure.jobspy_source import JobSpySource
from ..infrastructure.photon_location import PhotonLocationSearch
from ..infrastructure.ntfy_notifier import NtfyNotifier
from ..infrastructure.openrouter.credit import OpenRouterCreditManager
from ..infrastructure.resend_email import ResendEmailSender
from ..infrastructure.resume_converter import ResumeConverterService
from ..infrastructure.scoring_llm import ScoringLLMService
from ..infrastructure.search_runner import JobBoardSearchRunner
from ..infrastructure.sqlite.cost_history import SqliteCostHistoryRepo
from ..infrastructure.sqlite.email_tokens import SqliteEmailTokenRepo
from ..infrastructure.sqlite.jobs import SqliteJobRepo
from ..infrastructure.sqlite.poll_state import SqlitePollStateRepo
from ..infrastructure.sqlite.profiles import SqliteProfileRepo
from ..infrastructure.sqlite.rate_events import SqliteRateCounterRepo
from ..infrastructure.sqlite.sessions import SqliteSessionRepo
from ..infrastructure.sqlite.stripe_events import SqliteStripeEventRepo
from ..infrastructure.sqlite.tailor_history import SqliteTailorHistoryRepo
from ..infrastructure.sqlite.usage import SqliteUsageRepo
from ..infrastructure.sqlite.users import SqliteUserRepo
from ..infrastructure.sqlite.feedback import SqliteFeedbackRepo
from ..infrastructure.sqlite.waitlist import SqliteWaitlistRepo
from ..infrastructure.stripe_billing import StripeBillingGateway
from ..infrastructure.tailoring import TailoringLLMService
from . import config

log = logging.getLogger("jobwatch.container.wiring")

# ---------------------------------------------------------------- repos
_users = SqliteUserRepo()
_sessions = SqliteSessionRepo()
_email_tokens = SqliteEmailTokenRepo()
_profiles = SqliteProfileRepo()
_usage = SqliteUsageRepo()
_jobs = SqliteJobRepo()
_poll_state = SqlitePollStateRepo()
_tailor_history = SqliteTailorHistoryRepo()
_cost_history = SqliteCostHistoryRepo()
_waitlist = SqliteWaitlistRepo()
_feedback = SqliteFeedbackRepo()
_stripe_events = SqliteStripeEventRepo()
_rate_counters = SqliteRateCounterRepo()

# -------------------------------------------------------------- gateways
_email_sender = ResendEmailSender()
_resume_converter = ResumeConverterService()
_assist_llm = AssistLLMService()
_location_search = PhotonLocationSearch()
_notifier = NtfyNotifier()
_scoring = ScoringLLMService()
_tailoring = TailoringLLMService()
_cover_llm = CoverLetterLLMService()

# Job sources: built from config.JOB_SOURCES, in order — an official API
# source (Adzuna) is only buildable once its keys are configured, so a
# deployment that never sets ADZUNA_APP_ID/ADZUNA_APP_KEY gets exactly
# today's JobSpy-only behavior even if it explicitly lists "adzuna" (config
# already defaults JOB_SOURCES to "jobspy" alone in that case; this handles
# the explicit-but-unconfigured case too rather than raising).
_SOURCE_BUILDERS = {
    "adzuna": AdzunaSource,
    "jobspy": JobSpySource,
}


def _build_job_sources() -> list[tuple[str, object]]:
    sources = []
    for name in config.JOB_SOURCES:
        if name == "adzuna" and not (config.ADZUNA_APP_ID and config.ADZUNA_APP_KEY):
            log.warning("JOB_SOURCES lists 'adzuna' but ADZUNA_APP_ID/ADZUNA_APP_KEY "
                       "are unset; skipping")
            continue
        builder = _SOURCE_BUILDERS.get(name)
        if builder is None:
            log.warning("JOB_SOURCES lists unknown source %r; skipping", name)
            continue
        sources.append((name, builder()))
    return sources


_search_runner = JobBoardSearchRunner(_jobs, _build_job_sources())
_billing = StripeBillingGateway()
_credit = OpenRouterCreditManager()
_files = build_document_store()
# Disposable-email blocklist: only consulted when signup is actually open to
# the public (household/invite-mode deployments pass None -> SignUp/
# JoinWaitlist skip the check entirely, unchanged from before this existed).
_email_policy = DisposableEmailPolicy() if config.SIGNUP_MODE == "open" else None

# Public aliases: routes may call these directly for trivial reads/ownership
# checks that don't merit their own use case (tailor/cover/dashboard/editor
# routes' pre-flight validation and file-serving ownership checks) — see
# presentation/http/tailor_routes.py's tailor_endpoint, cover_endpoint,
# serve_pdf, serve_docx, _edit_doc; dashboard_routes.py's settings/welcome
# pages; presentation/http/_auth.py's session/action-token resolution. The
# underscored names above stay the construction-time singletons every use
# case below is built from.
jobs = _jobs
profiles = _profiles
users = _users
usage = _usage
notifier = _notifier
tailor_history = _tailor_history
sessions = _sessions
waitlist = _waitlist
feedback = _feedback
# admin_routes.py sets/reads the single "waitlist_wave" KV row (next-invite-
# wave countdown shown on the waitlist page) through this; get_kv/set_kv route
# via db.conn(), so it works on SQLite and Postgres alike.
poll_state = _poll_state
stripe_events = _stripe_events
# presentation/http/_shared.py's rate_capped enforces the durable per-IP/
# per-address daily caps against this directly.
rate_counters = _rate_counters
# billing_routes.py's webhook endpoint needs the raw gateway (parse_event),
# not just a use case, to verify the signature before HandleStripeEvent runs.
billing_gateway = _billing
# tests stub delete_key on this directly (DeleteAccount's external cleanup);
# no route calls it standalone today.
credit_manager = _credit

# ------------------------------------------------------------ auth use cases
# Eight use cases: the seven from the restructure plan, plus
# resend_confirmation which /resend-confirmation needs and which didn't fit
# cleanly into sign_up's single execute() method.
def _instant_access_try_consume() -> bool:
    """True iff admin-set Instant Access Mode has a slot open right now, in
    which case this call ALSO consumes one (decrements 'remaining', writes it
    back) — so every call here grants at most one signup. Auto-deactivates
    ('active': False) the moment the last slot is taken, so the very next
    caller (and GET /signup's form-vs-waitlist-page choice, via
    _shared.instant_access_open) sees it as off with no separate revert step.
    Stored as the poll_state KV 'instant_access_mode'; written by
    presentation/http/admin_routes.admin_instant_access. Same read-modify-
    write tradeoff as _beta_active/waitlist_wave above it — not wrapped in a
    transaction; acceptable at this app's traffic."""
    kv = _poll_state.get_kv("instant_access_mode") or {}
    if not kv.get("active"):
        return False
    remaining = kv.get("remaining") or 0
    if remaining <= 0:
        return False
    remaining -= 1
    _poll_state.set_kv("instant_access_mode", {
        **kv, "remaining": remaining, "active": remaining > 0})
    return True


sign_up = application.SignUp(_users, _email_tokens, _email_sender,
                             config.WEBHOOK_TOKEN, _waitlist,
                             config.BETA_USER_CAP, config.SIGNUP_MODE,
                             _email_policy, _sessions, config.SESSION_TTL_DAYS,
                             _instant_access_try_consume)
resend_confirmation = application.ResendConfirmation(_users, _email_tokens, _email_sender)
confirm_email = application.ConfirmEmail(
    _email_tokens, _users, _sessions, config.SESSION_TTL_DAYS)
log_in = application.LogIn(_users, _sessions, config.SESSION_TTL_DAYS)
log_out = application.LogOut(_sessions)
request_password_reset = application.RequestPasswordReset(
    _users, _email_tokens, _email_sender)
reset_password = application.ResetPassword(_email_tokens, _users, _sessions)
change_password = application.ChangePassword(_users, _sessions, config.SESSION_TTL_DAYS)
delete_account = application.DeleteAccount(
    _users, _sessions, _email_tokens, _profiles, _jobs, _usage,
    _tailor_history, _poll_state, _waitlist, _billing, _credit, _files,
    _cost_history)
export_account = application.ExportAccount(
    _users, _profiles, _jobs, _tailor_history, _usage)

# ------------------------------------------------------------- waitlist
# JoinWaitlist backs POST /waitlist (public form once the beta cap is
# reached); InviteFromWaitlist backs the ops invite endpoint (POST
# /ops/waitlist/invite) until an admin UI exists. SignUp above receives
# the same _waitlist repo + config.BETA_USER_CAP to enforce/redeem.
join_waitlist = application.JoinWaitlist(_waitlist, _email_policy)
invite_from_waitlist = application.InviteFromWaitlist(
    _waitlist, _email_sender, config.APP_BASE_URL)

# ---------------------------------------------------------- entitlements
# Per-tier limit dicts — the quota/capability every gated action reads for a
# user. GetEntitlement picks one by the user's effective tier (domain/
# entitlements.py). Keys:
#   score          daily scoring safety cap (same all tiers)
#   score_month    headline MONTHLY evaluation cap (the plan's main number)
#   searches       max saved searches
#   poll_min/max_per_day  per-tier floor/ceiling for the workload-scaled cadence
#   onboard        interview→draft drafts/mo (all tiers — anti-abuse ceiling)
#   upload         resume imports/mo (all tiers — anti-abuse ceiling)
#   improve        "Improve With AI"/mo (Premium only — the real assist)
#   tailor         SHARED monthly counter for tailored PDFs AND cover letters
#   cover          capability flag (1 = may generate cover letters at all)
#   score_with_resume  capability flag (1 = may feed resume into scoring)
# All the /mo numbers are metered by bump_usage_monthly; onboard/upload/improve
# are generous anti-abuse hard stops, not differentiators.
TIER_LIMITS = {
    "free": {
        "score": config.SCORE_DAILY_LIMIT, "score_month": config.FREE_SCORE_MONTHLY,
        "searches": 1, "poll_min_per_day": 2, "poll_max_per_day": 2,
        "onboard": config.ONBOARD_MONTHLY, "upload": config.UPLOAD_MONTHLY,
        "improve": 0, "tailor": 0, "cover": 0, "score_with_resume": 0,
    },
    "basic": {
        "score": config.SCORE_DAILY_LIMIT, "score_month": config.BASIC_SCORE_MONTHLY,
        "searches": 5, "poll_min_per_day": 2, "poll_max_per_day": 5,
        "onboard": config.ONBOARD_MONTHLY, "upload": config.UPLOAD_MONTHLY,
        "improve": 0, "tailor": config.TAILOR_MONTHLY_BASIC, "cover": 0,
        "score_with_resume": 1,
    },
    "premium": {
        "score": config.SCORE_DAILY_LIMIT, "score_month": config.PREMIUM_SCORE_MONTHLY,
        "searches": 100, "poll_min_per_day": 2, "poll_max_per_day": 8,
        "onboard": config.ONBOARD_MONTHLY, "upload": config.UPLOAD_MONTHLY,
        "improve": config.IMPROVE_MONTHLY_PREMIUM,
        "tailor": config.TAILOR_MONTHLY_PREMIUM, "cover": 1, "score_with_resume": 1,
    },
}
def _beta_active() -> bool:
    """True while admin-set beta mode is on and its optional end date (if any)
    hasn't passed — read live from the poll_state KV so a /admin/beta toggle
    takes effect at once. When the end date passes, this flips False on its own
    and every user falls back to their real tier (no migration, no cron).
    Stored by presentation/http/admin_routes.admin_beta; mirrored for UI by
    presentation/http/_shared.beta_mode."""
    from datetime import datetime, timezone
    kv = _poll_state.get_kv("beta_mode") or {}
    if not kv.get("active"):
        return False
    ends = kv.get("ends_at")
    if ends:
        try:
            if datetime.now(timezone.utc) >= datetime.fromisoformat(
                    ends.replace("Z", "+00:00")):
                return False
        except ValueError:
            pass
    return True


get_entitlement = application.GetEntitlement(
    _users, config.BILLING_ENABLED, TIER_LIMITS,
    config.ENTITLEMENT_CACHE_TTL_SECONDS, beta_active=_beta_active)
# The settings page's own Usage panel (application/get_usage_summary.py) —
# composed from get_entitlement above so a user's shown limits always match
# whatever GetEntitlement would actually enforce for them right now.
get_usage_summary = application.GetUsageSummary(_users, _usage, get_entitlement, _credit)

# ------------------------------------------------------- profile/resume/assist
save_profile = application.SaveProfile(_profiles)
save_resume = application.SaveResume(_profiles)
import_resume = application.ImportResume(_profiles, _usage, _resume_converter)
improve_criteria = application.ImproveCriteria(_usage, _assist_llm)
interview_criteria = application.InterviewCriteria(_usage, _assist_llm)
improve_resume = application.ImproveResume(_usage, _assist_llm)
interview_resume = application.InterviewResume(_usage, _assist_llm)
interview_searches = application.InterviewSearches(_usage, _assist_llm)
search_locations = application.SearchLocations(_location_search)

# ---------------------------------------------------------------- poll cycle
poll_user = application.PollUser(
    _profiles, _jobs, _usage, _poll_state, _notifier, _scoring, _search_runner,
    get_entitlement, config.JOBS_PER_POLL_CAP)
run_poll_cycle = application.RunPollCycle(
    _profiles, _poll_state, poll_user, config.POLL_CONCURRENCY,
    config.POLL_TARGET_JOBS_PER_DAY, config.POLL_MIN_PER_DAY,
    config.POLL_MAX_PER_DAY, config.JOBS_PER_POLL_CAP, get_entitlement)
poll_user_now = application.PollUserNow(_profiles, poll_user)
get_status = application.GetStatus(
    _profiles, _poll_state, config.JOBS_PER_POLL_CAP,
    config.POLL_TARGET_JOBS_PER_DAY, config.POLL_MIN_PER_DAY,
    config.POLL_MAX_PER_DAY, get_entitlement)
# GET /health's db write-probe (presentation/http/public_routes.py).
health_check = application.HealthCheck(_poll_state)
skip_poll = application.SkipPoll(
    _profiles, config.JOBS_PER_POLL_CAP, config.POLL_TARGET_JOBS_PER_DAY,
    config.POLL_MIN_PER_DAY, config.POLL_MAX_PER_DAY, get_entitlement)

# --------------------------------------------------------- tailor/cover/dash
# Public alias: file-serving routes call ensure_local() on this before
# handing a path to FileResponse (see presentation/http/tailor_routes.py).
docstore = _files
tailor_resume = application.TailorResume(
    _jobs, _profiles, _tailor_history, _notifier, _tailoring, _files)
generate_cover_letter = application.GenerateCoverLetter(
    _jobs, _tailor_history, _notifier, _cover_llm, _files)
evaluate_found_job = application.EvaluateFoundJob(
    _profiles, _jobs, _scoring, job_url_fetch.fetch_by_url,
    job_url_fetch.job_from_pasted, job_url_fetch.parse_job_url)
get_dashboard = application.GetDashboard(_jobs, _profiles, _tailor_history)
rerender_document = application.RerenderDocument(
    _tailor_history, _tailoring, config.TAILOR_OUTPUT_DIR, _files)
send_test_notification = application.SendTestNotification(
    _users, _notifier, _profiles)
regenerate_topic = application.RegenerateTopic(_users)
regenerate_action_token = application.RegenerateActionToken(_users)

# ---------------------------------------------------------------- digest
# Daily email digest of new matches (cron via apscheduler_runner at
# config.DIGEST_HOUR_UTC, guarded by _poll_guard._guarded_digest).
send_daily_digests = application.SendDailyDigests(
    _users, _profiles, _jobs, _poll_state, _email_sender,
    config.APP_BASE_URL or "/")

# Weekly operator email of new beta signups + new feedback (cron via
# apscheduler_runner at config.WEEKLY_SIGNUPS_HOUR_UTC, guarded by
# _poll_guard._guarded_weekly_signups). Reuses the admin dashboard URL.
send_weekly_signup_digest = application.SendWeeklySignupDigest(
    _users, _waitlist, _feedback, _email_sender, config.ADMIN_EMAILS,
    (config.APP_BASE_URL.rstrip("/") + "/admin") if config.APP_BASE_URL
    else "/admin")

# Engagement nudges: waitlist invitees who never signed up, and signed-up
# users stuck before criteria/searches are set (cron via apscheduler_runner
# at config.ENGAGEMENT_NUDGE_HOUR_UTC, guarded by
# _poll_guard._guarded_engagement_nudges).
send_engagement_nudges = application.SendEngagementNudges(
    _users, _profiles, _waitlist, _poll_state, _email_sender,
    config.APP_BASE_URL,
    (config.APP_BASE_URL.rstrip("/") + "/settings") if config.APP_BASE_URL
    else "/settings",
    config.ENGAGEMENT_NUDGE_AFTER_DAYS)

# Render (never send) the exact nudge email above for one waitlist entry or
# user — backs the /admin panel's "Preview" links.
preview_engagement_nudge = application.PreviewEngagementNudge(
    _users, _profiles, _waitlist, _email_sender,
    config.APP_BASE_URL,
    (config.APP_BASE_URL.rstrip("/") + "/settings") if config.APP_BASE_URL
    else "/settings")

# Site-wide feedback widget submissions (presentation/http/public_routes.py
# POST /api/feedback).
submit_feedback = application.SubmitFeedback(
    _feedback, config.FEEDBACK_MESSAGE_MAX_CHARS)

# -------------------------------------------------------------- billing
# Stripe handles payment methods (Checkout collects the card); plan changes
# and cancellation are driven on-site via the API (ChangePlan/CancelPlan),
# not the Stripe-hosted Billing Portal.
start_checkout = application.StartCheckout(_users, _billing, config.BILLING_ENABLED)
change_plan = application.ChangePlan(
    _users, _billing, config.BILLING_ENABLED, config.STRIPE_TIER_PRICES)
cancel_plan = application.CancelPlan(_users, _billing, config.BILLING_ENABLED)
revert_change = application.RevertChange(_users, _billing, config.BILLING_ENABLED)
handle_stripe_event = application.HandleStripeEvent(
    _users, _stripe_events, config.STRIPE_PRICE_TO_TIER, get_entitlement)

# ----------------------------------------------------------------- admin
list_users_admin = application.ListUsersAdmin(
    _users, _usage, _poll_state, _credit, _profiles,
    target_jobs_per_day=config.POLL_TARGET_JOBS_PER_DAY,
    min_polls_per_day=config.POLL_MIN_PER_DAY,
    max_polls_per_day=config.POLL_MAX_PER_DAY,
    jobs_per_poll_cap=config.JOBS_PER_POLL_CAP,
    jobs=_jobs, tailor_history=_tailor_history, cost_history=_cost_history,
    plan_prices=config.PLAN_MONTHLY_PRICE, get_entitlement=get_entitlement)
set_user_active = application.SetUserActive(_users, _sessions)
comp_user = application.CompUser(_users, get_entitlement)
set_score_limit = application.SetScoreLimit(_users, get_entitlement)
# All-users broadcast (end-of-beta notice). CTA points at /pricing.
notify_all_users = application.NotifyAllUsers(
    _users, _notifier, _email_sender,
    config.APP_BASE_URL
    + ("/settings#account" if config.SUNSET_DATE else "/pricing"))


def seed_admins() -> None:
    """Called once from app.py's startup hook. For every address in
    config.ADMIN_EMAILS with an existing, confirmed account, flip
    is_admin=1 if it isn't already — idempotent (a repeat boot with the
    same list is a silent no-op) and additive-only (see config.ADMIN_EMAILS'
    docstring: removing an address here never demotes an already-seeded
    admin). Unconfirmed/nonexistent addresses are skipped silently — an
    admin's first login still requires the normal signup+confirm flow."""
    for email in config.ADMIN_EMAILS:
        user = _users.get_user_by_email(email)
        if user and user.email_confirmed_at and not user.is_admin:
            _users.set_admin(user.id, True)
            log.info("seeded admin: %s", email)
