"""One user's own usage panel: today's counts vs their entitlement's daily
quota limits for every quota-gated kind, plus month-to-date OpenRouter
spend against their per-user credit cap.

Reuses the same "read UsageRepo.list_for_user, filter to today, count by
kind" aggregation ListUsersAdmin uses for the admin table's usage_today
column (application/list_users_admin.py) — same shape, but here every kind
tailor/cover/upload/assist/score is shown (the admin at-a-glance table only
shows three) and the limit is per-user (from GetEntitlement, so it reflects
that user's actual active/inactive state) rather than a single shared
active-tier dict.

entitlements is injected as a GetEntitlement *use case instance*, not a raw
UserRepo — same "compose one use case from another" shape RunPollCycle
already uses for its own get_entitlement dependency (application/
run_poll_cycle.py). That keeps the plan/is_admin -> limits policy decision
in exactly one place instead of being re-derived here.

spend is None whenever credit.key_info returns None: the credit-cap feature
is off (no OPENROUTER_MANAGEMENT_KEY), the user has no per-user key yet
(never made an LLM call), or the lookup itself failed — key_info already
folds every one of those into a safe None (see infrastructure/openrouter/
credit.py), so this use case just passes it through unchanged.
"""
from dataclasses import dataclass
from datetime import datetime, timezone

from ..domain.gateways import CreditManager
from ..domain.repositories import UsageRepo, UserRepo
from .get_entitlement import GetEntitlement

# The monthly quota-gated kinds a user can see usage for. All extras are now
# metered monthly (like evaluations). "tailor" is the SHARED counter for both
# tailored resumes and cover letters. "onboard"/"upload" are all-tier; "improve"
# is Premium-only. Evaluations ("score") is reported separately below.
USAGE_KINDS = ("tailor", "onboard", "upload", "improve")


def _this_month() -> str:
    """sqlite's strftime('%Y-%m','now') is UTC 'YYYY-MM' — the period key the
    monthly counters (bump_usage_monthly) write into usage.day."""
    return datetime.now(timezone.utc).strftime("%Y-%m")


@dataclass
class MonthUsage:
    used_this_month: int
    limit: int


@dataclass
class UsageSummary:
    usage: dict[str, MonthUsage]  # {"tailor": MonthUsage(...), "onboard": ...}
    # The headline per-tier evaluation cap (job scoring), metered per month.
    evaluations: MonthUsage
    tier: str                     # effective tier: free|basic|premium
    spend: dict | None = None     # {"usage": float, "limit": float}, or None


class GetUsageSummary:
    def __init__(self, users: UserRepo, usage: UsageRepo,
                entitlements: GetEntitlement, credit: CreditManager):
        self._users = users
        self._usage = usage
        self._entitlements = entitlements
        self._credit = credit

    def execute(self, user_id: str) -> UsageSummary:
        entitlement = self._entitlements.execute(user_id)
        month = _this_month()
        counts = {kind: 0 for kind in USAGE_KINDS}
        evals_this_month = 0
        for rec in self._usage.list_for_user(user_id):
            if rec.day != month:
                continue
            if rec.kind in counts:
                counts[rec.kind] = rec.count
            elif rec.kind == "score":
                evals_this_month = rec.count
        usage = {kind: MonthUsage(used_this_month=counts[kind],
                                  limit=entitlement.limits.get(kind, 0))
                 for kind in USAGE_KINDS}
        evaluations = MonthUsage(
            used_this_month=evals_this_month,
            limit=entitlement.limits.get("score_month", 0))

        # Spend is the premium/extras key's $ (tailoring/cover/assist) — the
        # meaningful cost; the eval key is pennies. None when there's no
        # premium key yet (user never used a paid feature).
        spend = None
        user = self._users.get_user(user_id)
        if user and user.openrouter_premium_key_hash:
            spend = self._credit.key_info(user.openrouter_premium_key_hash)
        return UsageSummary(usage=usage, evaluations=evaluations,
                            tier=entitlement.tier, spend=spend)
