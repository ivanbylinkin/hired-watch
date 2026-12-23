"""Consume a reset token and set a new password.

A reset link proves mailbox ownership, so a successful reset also confirms
the email and revokes every other session. Preserves app.py's former
reset_submit logic, including checking password length before touching the
token (an invalid-length password never burns a valid token).
"""
from ..domain.repositories import EmailTokenRepo, SessionRepo, UserRepo
from ._dto import ResetPasswordCommand, ResetPasswordResult
from ._security import hash_password, sha256

_MIN_PASSWORD_LEN = 10


class ResetPassword:
    def __init__(self, email_tokens: EmailTokenRepo, users: UserRepo,
                sessions: SessionRepo):
        self._email_tokens = email_tokens
        self._users = users
        self._sessions = sessions

    def execute(self, cmd: ResetPasswordCommand) -> ResetPasswordResult:
        if len(cmd.password) < _MIN_PASSWORD_LEN:
            return ResetPasswordResult(ok=False, reason="short_password")
        user_id = (self._email_tokens.consume_email_token(sha256(cmd.token), "reset")
                  if cmd.token else None)
        if not user_id:
            return ResetPasswordResult(ok=False, reason="invalid_token")
        self._users.set_password_hash(user_id, hash_password(cmd.password))
        self._users.confirm_email(user_id)  # a reset link proves mailbox ownership
        self._sessions.delete_user_sessions(user_id)
        return ResetPasswordResult(ok=True)
