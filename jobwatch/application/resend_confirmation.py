"""Resend the confirm-email token if the account exists and isn't confirmed
yet — no-leak: the response is identical either way.

Preserves app.py's former resend_confirmation logic. Not one of the seven
"core" auth use cases but split out the same way (one class, one
execute(cmd)) since /resend-confirmation is its own route with its own
rule (only resend to unconfirmed accounts).
"""
from ..domain.gateways import EmailSender
from ..domain.repositories import EmailTokenRepo, UserRepo
from ._dto import ResendConfirmationCommand, ResendConfirmationResult
from ._security import new_email_token


class ResendConfirmation:
    def __init__(self, users: UserRepo, email_tokens: EmailTokenRepo,
                email_sender: EmailSender):
        self._users = users
        self._email_tokens = email_tokens
        self._email_sender = email_sender

    def execute(self, cmd: ResendConfirmationCommand) -> ResendConfirmationResult:
        email = cmd.email.strip().lower()
        user = self._users.get_user_by_email(email)
        if user and not user.email_confirmed_at:
            token = new_email_token(self._email_tokens, user.id, "confirm")
            self._email_sender.send_confirmation(email, token)
        return ResendConfirmationResult(email=email)
