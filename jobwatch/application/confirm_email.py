"""Consume a confirm token, mark the account confirmed, and start a session
so the user lands signed in.

Preserves app.py's former confirm_email logic.
"""
from ..domain.repositories import EmailTokenRepo, SessionRepo, UserRepo
from ._dto import ConfirmEmailCommand, ConfirmEmailResult
from ._security import create_session, sha256


class ConfirmEmail:
    def __init__(self, email_tokens: EmailTokenRepo, users: UserRepo,
                sessions: SessionRepo, session_ttl_days: int):
        self._email_tokens = email_tokens
        self._users = users
        self._sessions = sessions
        self._session_ttl_days = session_ttl_days

    def execute(self, cmd: ConfirmEmailCommand) -> ConfirmEmailResult:
        user_id = (self._email_tokens.consume_email_token(sha256(cmd.token), "confirm")
                  if cmd.token else None)
        if not user_id:
            return ConfirmEmailResult(ok=False)
        self._users.confirm_email(user_id)
        # sign them straight in so the "set up your search" button just works
        token = create_session(self._sessions, user_id, self._session_ttl_days)
        return ConfirmEmailResult(ok=True, session_token=token)
