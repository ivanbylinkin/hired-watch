"""Resolve a user's per-tier poll floor/ceiling from their entitlement.

The cadence policy itself lives in domain/poll_schedule.py (pure, workload-
scaled, clamped to [min, max]); this just picks WHICH min/max apply — the
user's tier band (Free 2/2, Basic 2/5, Premium 2/8) when the entitlement
lookup is wired, or the global config defaults otherwise (older callers and
unit tests that construct these use cases without a GetEntitlement).
"""
from .get_entitlement import GetEntitlement


def poll_bounds(get_entitlement: GetEntitlement | None, user_id: str,
                default_min: int, default_max: int) -> tuple[int, int]:
    if get_entitlement is None:
        return default_min, default_max
    limits = get_entitlement.execute(user_id).limits
    return (limits.get("poll_min_per_day", default_min),
            limits.get("poll_max_per_day", default_max))
