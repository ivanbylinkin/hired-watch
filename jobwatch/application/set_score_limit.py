"""Admin-set a per-user override of the monthly evaluate cap
(limits["score_month"]) — a direct users-column write, modeled on comp_user.py.
`value=None` clears the override back to the tier default. GetEntitlement
applies the override in _resolve, so both the evaluate route and the poller
pick it up automatically; the invalidate call drops any cached entitlement so
the change is visible immediately rather than after the TTL.
"""
from ..domain.repositories import UserRepo
from .get_entitlement import GetEntitlement


class SetScoreLimit:
    def __init__(self, users: UserRepo,
                 get_entitlement: GetEntitlement | None = None):
        self._users = users
        self._get_entitlement = get_entitlement

    def execute(self, user_id: str, value: int | None) -> None:
        # A non-positive number is meaningless as a cap — treat it as a clear.
        if value is not None and value <= 0:
            value = None
        self._users.set_score_month_override(user_id, value)
        if self._get_entitlement is not None:
            self._get_entitlement.invalidate(user_id)
