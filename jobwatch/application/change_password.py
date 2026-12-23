"""Change the signed-in user's password: verify the current one, set the
new one, and revoke every other session while keeping this browser signed
in with a fresh session.

Preserves app.py's former change_password logic. The caller (route) is
responsible for authenticating the request and supplying user_id — this
use case re-fetches the user itself rather than trusting a caller-supplied
password_hash.
"""
from ..domain.repositories import SessionRepo, UserRepo
from ._dto import ChangePasswordCommand, ChangePasswordResult
from ._security import create_session, hash_password, verify_password


class ChangePassword:
    def __init__(self, users: UserRepo, sessions: SessionRepo, session_ttl_days: int):
        self._users = users
        self._sessions = sessions
        self._session_ttl_days = session_ttl_days

    def execute(self, cmd: ChangePasswordCommand) -> ChangePasswordResult:
        user = self._users.get_user(cmd.user_id)
        if not user or not verify_password(user.password_hash, cmd.current_password):
            return ChangePasswordResult(ok=False, reason="wrong_current")
        self._users.set_password_hash(user.id, hash_password(cmd.new_password))
        self._sessions.delete_user_sessions(user.id)  # keep this browser signed in
        token = create_session(self._sessions, user.id, self._session_ttl_days)
        return ChangePasswordResult(ok=True, session_token=token)
