"""NotifyAllUsers: the all-users broadcast (end-of-beta notice) loops every
account, reaches each on ntfy + email, isolates per-user failures, and counts
results. Modeled like the digest tests — plain fakes, no db/env.
"""
from jobwatch.application.notify_all_users import NotifyAllUsers
from jobwatch.domain.entities import User


def _user(uid, **over):
    fields = dict(id=uid, email=f"{uid}@example.com", password_hash="x",
                  ntfy_topic=f"jw-{uid}")
    fields.update(over)
    return User(**fields)


class FakeUsers:
    def __init__(self, users):
        self._users = users

    def list_all(self):
        return list(self._users)


class FakeNotifier:
    def __init__(self, fail_topics=()):
        self.calls = []
        self._fail = set(fail_topics)

    def send_simple(self, topic, title, body, click_url=None, **_kw):
        self.calls.append((topic, title, body, click_url))
        return topic not in self._fail


class FakeEmail:
    def __init__(self, raise_on=()):
        self.calls = []
        self._raise = set(raise_on)

    def send_announcement(self, email, display_name, subject, heading,
                          paragraphs, cta_label="", cta_url=""):
        if email in self._raise:
            raise RuntimeError("boom")
        self.calls.append((email, subject, cta_url))
        return True


def test_reaches_every_user_on_both_channels():
    users = FakeUsers([_user("a"), _user("b")])
    notifier, email = FakeNotifier(), FakeEmail()
    uc = NotifyAllUsers(users, notifier, email, "https://app/pricing")

    res = uc.execute("Beta ending", "You'll move to Free.")

    assert res.scanned == 2 and res.reached == 2 and res.skipped == 0
    assert len(notifier.calls) == 2
    assert notifier.calls[0] == ("jw-a", "Beta ending", "You'll move to Free.",
                                 "https://app/pricing")
    assert email.calls[0] == ("a@example.com", "Beta ending", "https://app/pricing")


def test_email_success_counts_even_if_ntfy_fails():
    users = FakeUsers([_user("a")])
    notifier = FakeNotifier(fail_topics=["jw-a"])   # ntfy returns False
    uc = NotifyAllUsers(users, notifier, FakeEmail(), "/pricing")
    res = uc.execute("t", "b")
    assert res.reached == 1 and res.skipped == 0    # email carried it


def test_per_user_error_is_isolated_and_counted_skipped():
    users = FakeUsers([_user("a"), _user("b")])
    # user a: ntfy fails AND email raises -> skipped; user b: fine -> reached
    notifier = FakeNotifier(fail_topics=["jw-a"])
    email = FakeEmail(raise_on=["a@example.com"])
    uc = NotifyAllUsers(users, notifier, email, "/pricing")
    res = uc.execute("t", "b")
    assert res.scanned == 2 and res.reached == 1 and res.skipped == 1


def test_missing_ntfy_topic_still_emails():
    users = FakeUsers([_user("a", ntfy_topic="")])
    notifier, email = FakeNotifier(), FakeEmail()
    uc = NotifyAllUsers(users, notifier, email, "/pricing")
    res = uc.execute("t", "b")
    assert notifier.calls == []      # no topic -> no push attempted
    assert res.reached == 1          # email reached them
