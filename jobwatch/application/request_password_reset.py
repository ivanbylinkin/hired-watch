"""Send a password-reset email if the account exists and is active — the
response is identical either way (no account enumeration).

Preserves app.py's former forgot_submit logic.
"""
from ..domain.gateways import EmailSender
from ..domain.repositories import EmailTokenRepo, UserRepo
from ._dto import RequestPasswordResetCommand, RequestPasswordResetResult
from ._security import new_email_token


class RequestPasswordReset:
    def __init__(self, users: UserRepo, email_tokens: EmailTokenRepo,
                email_sender: EmailSender):
        self._users = users
        self._email_tokens = email_tokens
        self._email_sender = email_sender

    def execute(self, cmd: RequestPasswordResetCommand) -> RequestPasswordResetResult:
        email = cmd.email.strip().lower()
        user = self._users.get_user_by_email(email)
        if user and user.is_active:
            token = new_email_token(self._email_tokens, user.id, "reset")
            self._email_sender.send_password_reset(email, token)
        # same response either way — no account enumeration
        return RequestPasswordResetResult(ok=True)
