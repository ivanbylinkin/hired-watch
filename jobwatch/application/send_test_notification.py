"""POST /api/ntfy/test: send a sample push so the user can confirm their
topic works. From app.py's former ntfy_test route body.

A successful publish also stamps profiles.ntfy_verified_at (ProfileRepo.
set_ntfy_verified) — the daily email digest's "auto" mode only emails users
who never got a test notification through (see send_daily_digests.py). A
failed publish leaves the stamp untouched.
"""
from ..domain.gateways import Notifier
from ..domain.repositories import ProfileRepo, UserRepo


class SendTestNotification:
    def __init__(self, users: UserRepo, notifier: Notifier,
                 profiles: ProfileRepo):
        self._users = users
        self._notifier = notifier
        self._profiles = profiles

    def execute(self, user_id: str) -> bool:
        user = self._users.get_user(user_id)
        name = (user.display_name if user else "") or "friend"
        topic = user.ntfy_topic if user else ""
        ok = self._notifier.send_simple(
            topic, "Hired Watch test",
            f"Notifications are working, {name}. Job alerts will look like this.")
        if ok:
            self._profiles.set_ntfy_verified(user_id)
        return ok
