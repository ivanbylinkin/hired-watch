"""POST /api/ntfy/regenerate-topic: mint a fresh ntfy topic for this user
(e.g. after the old one leaked). From app.py's former regenerate_topic
route body."""
from ..domain.repositories import UserRepo
from ._security import generate_ntfy_topic


class RegenerateTopic:
    def __init__(self, users: UserRepo):
        self._users = users

    def execute(self, user_id: str) -> str:
        topic = generate_ntfy_topic(user_id)
        self._users.set_ntfy_topic(user_id, topic)
        return topic
