"""Command/result dataclasses shared by the auth use cases.

Design choice — returns over exceptions: a use case returns a Result for
every *expected* outcome a route needs to branch on (wrong password,
duplicate email, expired token, unconfirmed account, ...) instead of
raising. Exceptions stay reserved for programmer errors (a missing
dependency, a violated invariant) that no route is meant to handle. This
keeps route code a flat "cmd = ...; result = use_case.execute(cmd); map
result -> response" without try/except sprawl, and keeps use cases
testable by asserting on plain field values instead of exception types.

Results never carry HTML, status codes, or cookies — only data. The route
layer (still app.py, for now) picks the exact response shape from the
fields here, e.g. `result.reason == "unconfirmed"` maps to a 200
check-email page while `result.reason == "invalid_credentials"` maps to a
401 login page with the same on-the-wire message either way.

Every *Command carries only what its use case needs to decide the outcome;
things that are purely transport-level (the "next" redirect target, rate
limiting, which cookie attributes to set) stay out of these and are handled
by the route.
"""
from dataclasses import dataclass, field


@dataclass
class SignUpCommand:
    invite: str
    email: str
    password: str
    display_name: str
    invite_token: str = ""      # one-time waitlist invite token (raw); only
                                # consulted when the beta user cap is active
                                # and already reached
    tos_accepted: bool = False  # required (validation error if False) only
                                # when SignUp was built with signup_mode="open"


@dataclass
class SignUpResult:
    ok: bool
    email: str              # normalized (stripped/lowercased); echoed back either way
    display_name: str       # normalized (stripped); echoed back on error re-render
    error: str | None = None    # None if ok, else the exact message to show
    created: bool = False       # True only for a genuinely new account (not the
                                 # duplicate-email no-leak path) — for logging only
    reason: str | None = None   # None unless a distinguished failure the route
                                 # branches on: "beta_full" (cap reached, no
                                 # valid waitlist invite token)
    session_token: str | None = None  # set only for an Instant Access Mode
                                       # signup — the route signs them straight
                                       # in instead of showing check_email_page


@dataclass
class JoinWaitlistCommand:
    email: str


@dataclass
class JoinWaitlistResult:
    ok: bool
    email: str                  # normalized (stripped/lowercased)
    error: str | None = None    # None if ok (already-listed is ok — idempotent,
                                # no membership leak), else the message to show


@dataclass
class InviteFromWaitlistCommand:
    email: str


@dataclass
class InviteFromWaitlistResult:
    ok: bool
    email: str                   # normalized (stripped/lowercased)
    # None if ok, else "not_found" (address isn't on the waitlist) |
    # "send_failed" (token stored but the invite email didn't go out —
    # safe to retry: a re-invite issues a fresh token)
    reason: str | None = None


@dataclass
class LogInCommand:
    email: str
    password: str


@dataclass
class LogInResult:
    ok: bool
    email: str                  # normalized; echoed back on failure re-render
    reason: str | None = None   # None if ok, else "invalid_credentials" | "unconfirmed"
    session_token: str | None = None    # raw cookie value, set iff ok


@dataclass
class LogOutCommand:
    raw_token: str


@dataclass
class LogOutResult:
    ok: bool = True


@dataclass
class ConfirmEmailCommand:
    token: str


@dataclass
class ConfirmEmailResult:
    ok: bool
    session_token: str | None = None    # raw cookie value, set iff ok


@dataclass
class ResendConfirmationCommand:
    email: str


@dataclass
class ResendConfirmationResult:
    email: str    # normalized; the no-leak response is identical whether or
                  # not the account exists / is already confirmed


@dataclass
class RequestPasswordResetCommand:
    email: str


@dataclass
class RequestPasswordResetResult:
    ok: bool = True    # always True — no-leak response is identical whether
                       # or not the account exists


@dataclass
class ResetPasswordCommand:
    token: str
    password: str


@dataclass
class ResetPasswordResult:
    ok: bool
    reason: str | None = None    # None if ok, else "short_password" | "invalid_token"


@dataclass
class ChangePasswordCommand:
    user_id: str
    current_password: str
    new_password: str


@dataclass
class ChangePasswordResult:
    ok: bool
    reason: str | None = None    # None if ok, else "wrong_current"
    session_token: str | None = None    # raw new cookie value, set iff ok


@dataclass
class DeleteAccountCommand:
    user_id: str
    password: str = ""
    # Admin-only: skip password verification entirely. Only
    # presentation/http/admin_routes.py's delete route may set this — every
    # other caller (the user's own account-deletion flow in
    # account_routes.py) must always verify the password.
    force: bool = False


@dataclass
class DeleteAccountResult:
    ok: bool
    reason: str | None = None    # None if ok, else "bad_password"


@dataclass
class ExportAccountCommand:
    user_id: str


@dataclass
class ExportAccountResult:
    ok: bool
    data: dict | None = None            # data.json's contents, set iff ok
    filenames: list[str] | None = None  # tailored files to zip alongside data.json
    reason: str | None = None           # None if ok, else "quota" | "not_found"


# ------------------------------------------------------- profile / resume
#
# Input caps (criteria <=8k chars, effort_prompt <=2k chars, <=100 searches,
# resume <=50k chars) are enforced by app.py's pydantic request models
# (ProfileUpdate/SearchSpec) before a command ever reaches these use cases —
# that's presentation-layer request validation, not a domain rule, so it
# stays in the route. SaveResume re-checks the resume cap itself since its
# route reads a raw request body, not a validated pydantic model.

@dataclass
class SaveProfileCommand:
    user_id: str
    fields: dict    # ProfileUpdate.model_dump() shape (searches as list[dict])


@dataclass
class SaveProfileResult:
    ok: bool = True


@dataclass
class SaveResumeCommand:
    user_id: str
    markdown: str


@dataclass
class SaveResumeResult:
    ok: bool
    error: str | None = None    # None if ok, else "too_large"


@dataclass
class ImportResumeCommand:
    user_id: str
    filename: str
    data: bytes
    limit: int    # entitlement.limits["upload"] — set by the route


@dataclass
class ImportResumeResult:
    ok: bool
    markdown: str = ""
    note: str = ""
    reason: str | None = None    # None if ok, else "quota" | "bad_file"
    error: str = ""              # the extracted ImportError_ message, set iff reason=="bad_file"


# ------------------------------------------------------------------ assist
#
# Same returns-over-exceptions shape for all four: a quota bump can reject
# (reason="quota"), or the AssistLLM gateway call can fail for any reason —
# a bad/rate-limited model response, a network error — (reason="llm_error",
# error=str(exception)). The route composes the exact user-facing message
# in both cases, matching what app.py raised before this moved out.

@dataclass
class ImproveCriteriaCommand:
    user_id: str
    criteria: str
    limit: int    # entitlement.limits["assist"] — set by the route


@dataclass
class ImproveCriteriaResult:
    ok: bool
    criteria: str = ""
    reason: str | None = None
    error: str = ""


@dataclass
class InterviewCriteriaCommand:
    user_id: str
    answers: dict[str, str]
    limit: int    # entitlement.limits["assist"] — set by the route


@dataclass
class InterviewCriteriaResult:
    ok: bool
    criteria: str = ""
    effort_prompt: str = ""
    reason: str | None = None
    error: str = ""


@dataclass
class ImproveResumeCommand:
    user_id: str
    markdown: str
    limit: int    # entitlement.limits["assist"] — set by the route


@dataclass
class ImproveResumeResult:
    ok: bool
    markdown: str = ""
    reason: str | None = None
    error: str = ""


@dataclass
class InterviewResumeCommand:
    user_id: str
    answers: dict[str, str]
    limit: int    # entitlement.limits["assist"] — set by the route


@dataclass
class InterviewResumeResult:
    ok: bool
    markdown: str = ""
    reason: str | None = None
    error: str = ""


@dataclass
class InterviewSearchesCommand:
    user_id: str
    answers: dict[str, str]
    limit: int    # entitlement.limits["assist"] — set by the route


@dataclass
class InterviewSearchesResult:
    ok: bool
    # each: {search_term, location, is_remote, results_wanted, hours_old}
    searches: list[dict] = field(default_factory=list)
    reason: str | None = None
    error: str = ""


# ---------------------------------------------------------------- dashboard

@dataclass
class GetDashboardCommand:
    user_id: str
    min_fit: int
    q: str = ""
    tailored_only: bool = False


@dataclass
class GetDashboardResult:
    jobs: list[dict]            # Job entities, flattened (dataclasses.asdict)
    tailorable: bool
    coverable: bool
    history: dict[str, list[dict]]   # {job_id: [TailorHistoryEntry as dict, ...]}
    needs_setup: bool


# ------------------------------------------------------------------- editor

# -------------------------------------------------------------- billing
#
# Same returns-over-exceptions shape as the auth use cases. BILLING_ENABLED
# is injected into StartCheckout/ChangePlan/CancelPlan via ctor (not read from
# config directly — application stays config-free), so `reason ==
# "billing_disabled"` is reachable in a plain unit test without monkeypatching
# environment variables.

@dataclass
class StartCheckoutCommand:
    user_id: str
    tier: str = "premium"   # which paid tier to subscribe to (basic|premium)


@dataclass
class StartCheckoutResult:
    ok: bool
    url: str = ""
    # None if ok, else "billing_disabled" | "user_not_found" | "invalid_tier"
    reason: str | None = None


@dataclass
class ChangePlanCommand:
    user_id: str
    tier: str    # target paid tier (basic|premium)


@dataclass
class ChangePlanResult:
    ok: bool
    # True when the switch was deferred to the next billing cycle (a downgrade)
    # rather than applied immediately (an upgrade). Lets the UI message it.
    deferred: bool = False
    # None if ok, else "billing_disabled" | "user_not_found" |
    # "no_subscription" | "invalid_tier"
    reason: str | None = None


@dataclass
class RevertChangeCommand:
    user_id: str


@dataclass
class RevertChangeResult:
    ok: bool
    # None if ok, else "billing_disabled" | "user_not_found" | "no_subscription"
    reason: str | None = None


@dataclass
class CancelPlanCommand:
    user_id: str


@dataclass
class CancelPlanResult:
    ok: bool
    # None if ok, else "billing_disabled" | "user_not_found" | "no_subscription"
    reason: str | None = None


@dataclass
class HandleStripeEventCommand:
    event: dict    # already signature-verified + parsed (BillingGateway.parse_event)


@dataclass
class HandleStripeEventResult:
    # Always True — an unhandled/malformed-but-parseable event is still a
    # 200 (see module docstring in handle_stripe_event.py): Stripe must not
    # be given a reason to retry an event this app has already seen or
    # deliberately ignores.
    ok: bool = True
    duplicate: bool = False    # event id already processed (stripe_events)
    ignored: bool = False      # event type not handled


@dataclass
class RerenderDocumentCommand:
    user_id: str
    name: str          # the tailored pdf's filename (the document key)
    markdown: str


@dataclass
class RerenderDocumentResult:
    ok: bool
    message: str = ""
    # None if ok, else "not_found" | "no_source" | "too_large" | "render_failed"
    reason: str | None = None
