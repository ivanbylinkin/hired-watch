"""Disposable-email-domain blocklist, backed by the `disposable-email-
domains` pip package's static (community-maintained) domain set.

See domain.gateways.EmailPolicy. Only wired in when SIGNUP_MODE=open —
container/wiring.py passes an instance of this class as the email_policy
dependency to SignUp/JoinWaitlist in that case, and None otherwise.
"""
from disposable_email_domains import blocklist


class DisposableEmailPolicy:
    """Implements domain.gateways.EmailPolicy against the package's blocklist
    set. Membership check only — no network call, no local mutation of the
    imported set."""

    def is_disposable(self, domain: str) -> bool:
        return domain.strip().lower() in blocklist
