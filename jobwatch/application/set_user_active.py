"""Admin disable/enable an account.

Disabling also kills every live session (immediate lockout) rather than
relying solely on is_active=0 being honored on the next auth check (it
already is — see SessionRepo.get_session_user's `AND u.is_active=1` join —
but that only stops *future* lookups; an admin clicking "disable" expects
the user's current session to die right away, same as DeleteAccount's own
session cleanup). Enabling just flips the flag back; there's no session to
restore, the user logs in again normally.
"""
from ..domain.repositories import SessionRepo, UserRepo


class SetUserActive:
    def __init__(self, users: UserRepo, sessions: SessionRepo):
        self._users = users
        self._sessions = sessions

    def execute(self, user_id: str, active: bool) -> None:
        self._users.set_active(user_id, active)
        if not active:
            self._sessions.delete_user_sessions(user_id)
