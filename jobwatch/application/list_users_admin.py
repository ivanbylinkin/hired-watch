"""Every account, for the admin panel's user table: identity, plan,
admin/active flags, today's usage counts, last poll status, and (when
include_spend) OpenRouter month-to-date spend.

This fans out over UserRepo/UsageRepo/PollStateRepo/CreditManager directly
rather than composing several single-purpose use cases: the admin table
needs one row per user built from a handful of repos with no domain policy
in between (unlike, say, GetEntitlement's plan -> access decision), so a
thin read-only fan-out here is simpler than a use case in front of every
other use case just to read. "Admin reads mostly repos" per the plan.
"""
from dataclasses import dataclass, field
from datetime import datetime, timezone

from ..domain import poll_schedule, poll_skip
from ..domain.gateways import CreditManager
from ..domain.poll_eligibility import not_pollable_reason
from ..domain.repositories import (CostHistoryRepo, JobRepo, PollStateRepo,
                                   ProfileRepo, TailorHistoryRepo, UsageRepo,
                                   UserRepo)
from .get_entitlement import GetEntitlement
from .poll_cadence import poll_bounds
from .send_engagement_nudges import onboarding_nudge_key, onboarding_optout_key

# The three quota kinds shown in the admin table (matches the plan; upload/
# assist/export exist too but aren't part of this at-a-glance view).
_USAGE_KINDS = ("tailor", "cover", "score")


def _today() -> str:
    """sqlite's date('now') is UTC 'YYYY-MM-DD' — usage.day (see
    infrastructure/sqlite/usage.py's bump_usage) is written in exactly this
    format, so this is the key today's counts are filtered on."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _this_month() -> str:
    """UTC 'YYYY-MM' — the period key for the current-month stats. Matches the
    'YYYY-MM' prefix of first_seen/created_at and the cost_history month key."""
    return datetime.now(timezone.utc).strftime("%Y-%m")


def _months_active(created_at: str | None) -> int:
    """Whole calendar months the account has existed, counting the signup
    month as month 1 (so a brand-new account is 1, not 0). Drives lifetime
    revenue = monthly price x months active — an approximation that assumes
    the current plan held for the account's whole life (see the class
    docstring / the admin panel's 'lifetime revenue' caveat)."""
    if not created_at:
        return 1
    try:
        c = datetime.fromisoformat(created_at[:19].replace(" ", "T"))
    except ValueError:
        return 1
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    months = (now.year - c.year) * 12 + (now.month - c.month) + 1
    return max(1, months)


@dataclass
class UserStats:
    """The lifetime + current-month economics shown in a user's expandable
    admin-panel detail row. Counts come from the jobs/tailor_history tables;
    cost from the cost_history snapshots (current month is the live OpenRouter
    reading); revenue from the plan's monthly price x months active."""
    tailored_resumes_total: int = 0
    tailored_resumes_month: int = 0
    cover_letters_total: int = 0
    cover_letters_month: int = 0
    evaluated_total: int = 0
    evaluated_month: int = 0
    notified_total: int = 0
    notified_month: int = 0
    cost_lifetime: float = 0.0
    cost_month: float = 0.0
    revenue_lifetime: float = 0.0
    revenue_month: float = 0.0
    months_active: int = 1

    @property
    def margin_lifetime(self) -> float:
        return self.revenue_lifetime - self.cost_lifetime

    @property
    def margin_month(self) -> float:
        return self.revenue_month - self.cost_month


def _poll_status_str(status: dict | None) -> str:
    """A human-readable one-liner for a user's poll_state 'status:{id}' row.
    No row at all means the user has never been through a poll cycle."""
    if not status:
        return "never polled"
    if status.get("running"):
        return f"running — {status.get('phase') or 'starting'}"
    if status.get("error"):
        return f"error: {status['error']}"
    return (f"idle — new {status.get('new_jobs', 0)}, "
           f"scored {status.get('scored', 0)}, notified {status.get('notified', 0)}")


@dataclass
class UserRow:
    id: str
    email: str
    display_name: str
    created_at: str | None
    plan: str
    trial_ends_at: str | None
    is_admin: bool
    is_active: bool
    usage_today: dict[str, int] = field(default_factory=dict)  # {"tailor": n, "cover": n, "score": n}
    poll_status: str = "never polled"
    spend: dict | None = None    # {"usage": float, "limit": float}, or None
    # Per-user cadence, computed from search volume (domain/poll_schedule.py) —
    # not a stored quota. last_poll_at drives when the next poll is due.
    polls_per_day: int = 0
    interval_minutes: int = 0
    last_poll_at: str | None = None
    # Lifetime + month economics, populated only when execute(include_spend=True)
    # and the jobs/tailor_history/cost_history repos are wired (the admin page).
    stats: UserStats | None = None
    # Active skip window resume time (naive-local ISO), or None. When set and
    # still in the future the scheduled cycle drops this user — the reason the
    # user shows "due now" cadence yet never actually polls. See poll_skip.py.
    poll_skip_until: str | None = None
    # Why the scheduled cycle skips this user, or "" if it polls them. Mirrors
    # ProfileRepo.list_pollable_profiles' filter (confirmed + active user +
    # active profile + searches + criteria). Empty searches/criteria don't show
    # anywhere else in the table, so a user could sit "due now" forever while
    # silently excluded — this names the reason. Skip windows are shown by the
    # cadence column, not here.
    not_pollable_reason: str = ""
    # Admin per-user override of the monthly evaluate cap; None = tier default.
    # Editable from the admin user row. See application/set_score_limit.py.
    score_month_override: int | None = None
    # The onboarding-nudge sweep's state for this user (application/
    # send_engagement_nudges.py's poll_state KV markers) — the admin panel's
    # "Onboarding" column and its Preview/Mute actions. sent_at is None until
    # a nudge has actually gone out (or if the account never stalled at all);
    # muted reflects an admin-set opt-out, independent of whether one was sent.
    nudge_sent_at: str | None = None
    nudge_muted: bool = False


class ListUsersAdmin:
    def __init__(self, users: UserRepo, usage: UsageRepo, poll_state: PollStateRepo,
                credit: CreditManager | None = None, profiles: ProfileRepo | None = None,
                target_jobs_per_day: int = 200, min_polls_per_day: int = 2,
                max_polls_per_day: int = 12, jobs_per_poll_cap: int = 250,
                jobs: JobRepo | None = None,
                tailor_history: TailorHistoryRepo | None = None,
                cost_history: CostHistoryRepo | None = None,
                plan_prices: dict[str, float] | None = None,
                get_entitlement: GetEntitlement | None = None):
        self._users = users
        self._usage = usage
        self._poll_state = poll_state
        self._credit = credit
        self._profiles = profiles
        self._target = target_jobs_per_day
        self._min_per_day = min_polls_per_day
        self._max_per_day = max_polls_per_day
        self._jobs_per_poll_cap = jobs_per_poll_cap
        self._jobs = jobs
        self._tailor_history = tailor_history
        self._cost_history = cost_history
        self._plan_prices = plan_prices or {}
        # Same per-tier poll floor/ceiling the scheduler's due-gate uses
        # (RunPollCycle._is_due). Without it the admin table computes cadence
        # from the global 2..12 band and shows a shorter interval / "due now"
        # than the user's tier actually gets — the panel disagrees with the
        # real scheduler. See poll_cadence.poll_bounds.
        self._get_entitlement = get_entitlement

    def _build_stats(self, user, spend: dict | None) -> UserStats:
        """Lifetime + month economics for one user. Snapshots the live
        month-to-date OpenRouter spend into cost_history first, so the lifetime
        total (sum of every month's snapshot) includes the current month — see
        infrastructure/sqlite/cost_history.py for why we snapshot at all."""
        month = _this_month()
        prefix = month + "%"
        jstats = self._jobs.stats_for_user(user.id, prefix)
        tstats = self._tailor_history.counts_for_user(user.id, prefix)

        cost_month = float(spend["usage"]) if spend else 0.0
        self._cost_history.snapshot(user.id, month, cost_month)
        cost_lifetime = self._cost_history.total_for_user(user.id)

        price = self._plan_prices.get(user.plan, 0.0)
        months = _months_active(user.created_at)
        return UserStats(
            tailored_resumes_total=tstats["resume_total"],
            tailored_resumes_month=tstats["resume_month"],
            cover_letters_total=tstats["cover_total"],
            cover_letters_month=tstats["cover_month"],
            evaluated_total=jstats["eval_total"],
            evaluated_month=jstats["eval_month"],
            notified_total=jstats["notif_total"],
            notified_month=jstats["notif_month"],
            cost_lifetime=cost_lifetime, cost_month=cost_month,
            revenue_lifetime=price * months, revenue_month=price,
            months_active=months)

    def execute(self, include_spend: bool = False) -> list[UserRow]:
        today = _today()
        # Full economics only for the admin page (include_spend) and only when
        # the stat repos are wired — keeps the lighter callers/tests untouched.
        want_stats = (include_spend and self._jobs is not None
                      and self._tailor_history is not None
                      and self._cost_history is not None)
        all_status = self._poll_state.load_all_user_status()
        # Authoritative "will the cycle poll this user?" set — the same repo
        # method RunPollCycle uses, so the admin flag can never drift from the
        # scheduler's actual decision. include_skipped=True keeps the hard
        # filter (confirmed + active + searches + criteria) but leaves skipped
        # users IN: skip is a separate, transient state shown by the cadence
        # column, not a "misconfigured" exclusion. A user absent here is
        # genuinely dropped from every cycle.
        eligible_ids = (
            {p.user_id for p in self._profiles.list_pollable_profiles(include_skipped=True)}
            if self._profiles else set())
        rows = []
        for user in self._users.list_all():
            counts = {kind: 0 for kind in _USAGE_KINDS}
            for rec in self._usage.list_for_user(user.id):
                if rec.day == today and rec.kind in counts:
                    counts[rec.kind] = rec.count
            spend = None
            if include_spend and self._credit is not None:
                # Total OpenRouter spend spans BOTH scoped keys: the premium/
                # extras key (tailor/cover/assist) and the cheap eval key
                # (scoring). Sum usage AND limit across whichever exist so the
                # spend column — and the cost_month/margin it feeds in
                # _build_stats — reflect the user's full spend, not just extras.
                parts = [
                    info for info in (
                        self._credit.key_info(h)
                        for h in (user.openrouter_premium_key_hash,
                                  user.openrouter_key_hash) if h)
                    if info]
                if parts:
                    spend = {"usage": sum(p["usage"] for p in parts),
                             "limit": sum(p["limit"] for p in parts)}
            prof = self._profiles.get_profile(user.id) if self._profiles else None
            searches = prof.searches() if prof else []
            # Authoritative flag from the repo; the helper only names WHY. Fall
            # back to a generic label if the repo excludes a user the helper
            # can't explain (the two drifting is itself worth surfacing).
            reason = ""
            if self._profiles and user.id not in eligible_ids:
                reason = not_pollable_reason(user, prof) or "excluded from cycle"
            min_pd, max_pd = poll_bounds(
                self._get_entitlement, user.id, self._min_per_day, self._max_per_day)
            ppd = poll_schedule.polls_per_day(
                searches, self._target, min_pd, max_pd, self._jobs_per_poll_cap)
            interval = poll_schedule.interval_minutes(
                searches, self._target, min_pd, max_pd, self._jobs_per_poll_cap)
            nudge_marker = self._poll_state.get_kv(onboarding_nudge_key(user.id))
            nudge_muted = bool(
                (self._poll_state.get_kv(onboarding_optout_key(user.id)) or {}).get("on"))
            rows.append(UserRow(
                id=user.id, email=user.email, display_name=user.display_name,
                created_at=user.created_at, plan=user.plan,
                trial_ends_at=user.trial_ends_at, is_admin=bool(user.is_admin),
                is_active=bool(user.is_active), usage_today=counts,
                poll_status=_poll_status_str(all_status.get(user.id)),
                spend=spend, polls_per_day=ppd, interval_minutes=interval,
                last_poll_at=prof.last_poll_at if prof else None,
                poll_skip_until=prof.poll_skip_until if prof else None,
                not_pollable_reason=reason,
                score_month_override=user.score_month_override,
                nudge_sent_at=(nudge_marker or {}).get("at"),
                nudge_muted=nudge_muted,
                stats=self._build_stats(user, spend) if want_stats else None))
        return rows
