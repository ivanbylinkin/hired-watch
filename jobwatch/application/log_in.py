"""Verify credentials and start a session, or report why not.

Preserves app.py's former login_submit logic — including the timing-safe
"unknown email" path (dummy_verify) and the opportunistic argon2 rehash on
a successful login. Rate limiting is transport-level and stays in the route.
"""
from ..domain.repositories import SessionRepo, UserRepo
from ._dto import LogInCommand, LogInResult
from ._security import (create_session, dummy_verify, hash_password,
                        needs_rehash, verify_password)


class LogIn:
    def __init__(self, users: UserRepo, sessions: SessionRepo, session_ttl_days: int):
        self._users = users
        self._sessions = sessions
        self._session_ttl_days = session_ttl_days

    def execute(self, cmd: LogInCommand) -> LogInResult:
        email = cmd.email.strip().lower()
        user = self._users.get_user_by_email(email)
        if not user or not user.is_active:
            dummy_verify()  # uniform timing vs. real accounts
            return LogInResult(ok=False, email=email, reason="invalid_credentials")
        if not verify_password(user.password_hash, cmd.password):
            return LogInResult(ok=False, email=email, reason="invalid_credentials")
        if not user.email_confirmed_at:
            return LogInResult(ok=False, email=email, reason="unconfirmed")
        if needs_rehash(user.password_hash):
            self._users.set_password_hash(user.id, hash_password(cmd.password))
        token = create_session(self._sessions, user.id, self._session_ttl_days)
        return LogInResult(ok=True, email=email, session_token=token)
