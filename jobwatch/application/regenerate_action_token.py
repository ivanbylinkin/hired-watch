"""POST /api/action-token/regenerate: mint a fresh action token (the ntfy
button/edit-link credential), invalidating every previously sent link. From
app.py's former regenerate_action_token route body."""
from ..domain.repositories import UserRepo
from ._security import new_action_token


class RegenerateActionToken:
    def __init__(self, users: UserRepo):
        self._users = users

    def execute(self, user_id: str) -> None:
        self._users.set_action_token(user_id, new_action_token(user_id))
