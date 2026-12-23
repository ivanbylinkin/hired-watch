"""One user's 'run now' button: scrape+score just them. From poller.py's
former poll_user_now."""
import logging
from datetime import datetime

from ..domain import poll_skip
from ..domain.repositories import ProfileRepo
from .poll_user import PollUser

log = logging.getLogger("jobwatch.application.poll_user_now")


class PollUserNow:
    def __init__(self, profiles: ProfileRepo, poll_user: PollUser):
        self._profiles = profiles
        self._poll_user = poll_user

    def execute(self, user_id: str) -> None:
        """Ignores an active skip window (an explicit admin click is a one-shot
        override; scheduled cycles still skip them until it lapses)."""
        prof = next((p for p in self._profiles.list_pollable_profiles(include_skipped=True)
                    if p.user_id == user_id), None)
        if prof is None:
            log.info("user %s not pollable (inactive/unconfirmed/no searches), "
                     "ignoring run-now", user_id)
            return
        # Started while skipping -> the click overrides the window for this run.
        # Started while not skipping -> keep honoring it, so a skip pressed
        # mid-run stops it.
        skipping = poll_skip.is_skipped(
            self._profiles.get_poll_skip_until(user_id), datetime.now())
        self._poll_user.execute(prof, honor_skip=not skipping, fresh_status=True)
