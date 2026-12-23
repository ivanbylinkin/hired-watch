"""Admin-grant an account free access ("comped") — a direct plan write, not
a billing event: no Stripe checkout/subscription is involved, so
trial_ends_at/current_period_end stay None (a comped account isn't on a
Stripe billing cycle at all). GetEntitlement's policy already treats
PLAN_COMPED as active (see domain/entitlements.py's _ACTIVE_PLANS), so this
alone is enough to unlock write/LLM access when billing is on.
"""
from ..domain import entitlements as ent
from ..domain.repositories import UserRepo
from .get_entitlement import GetEntitlement


class CompUser:
    def __init__(self, users: UserRepo,
                 get_entitlement: GetEntitlement | None = None):
        self._users = users
        # Comping changes the user's plan -> their entitlement; drop any cached
        # copy so the grant is visible immediately, not after the TTL.
        self._get_entitlement = get_entitlement

    def execute(self, user_id: str) -> None:
        self._users.set_plan(user_id, ent.PLAN_COMPED, None, None)
        if self._get_entitlement is not None:
            self._get_entitlement.invalidate(user_id)
