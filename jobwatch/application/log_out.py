"""Delete a session (sign the browser out).

Preserves app.py's former logout logic; clearing the cookie itself is a
transport-level response detail and stays in the route.
"""
from ..domain.repositories import SessionRepo
from ._dto import LogOutCommand, LogOutResult
from ._security import sha256


class LogOut:
    def __init__(self, sessions: SessionRepo):
        self._sessions = sessions

    def execute(self, cmd: LogOutCommand) -> LogOutResult:
        if cmd.raw_token:
            self._sessions.delete_session(sha256(cmd.raw_token))
        return LogOutResult(ok=True)
