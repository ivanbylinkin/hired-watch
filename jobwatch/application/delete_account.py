"""Delete a user's account entirely: verify their password, then best-effort
clean up external state (Stripe subscription/customer, the per-user
OpenRouter key), delete every tailored file on disk, and delete every row
across every table that references this user_id (or, for the waitlist,
their email).

Command.force=True skips the password check (admin delete, presentation/
http/admin_routes.py — an admin can't be expected to know a user's
password); every other caller still verifies it. See the Command's own
docstring for the exact restriction.

Ordering: filenames must be read out of tailor_history and jobs BEFORE
those rows are deleted — once gone, there's nothing left to hand FileStore.
External cleanup (Stripe, OpenRouter) runs first and is entirely best-effort
— each step wrapped in its own try/except (log + continue) so a third-party
outage never blocks the local deletion the user actually asked for. Row
deletion is sequential, one repo call per table (no cross-table transaction
at this layer — each infrastructure.sqlite.connection.conn() call opens and
commits its own connection); every step here is idempotent, so a crash
mid-sequence just means a retry finishes the job; there's no concurrent
reader of a half-deleted account to worry about in practice.

Not deleted (deliberately, see the plan): rate_events rows keyed by this
user's email (the "email_addr" bucket) — those are bare daily attempt
counters, not personal content, and a low enough privacy concern that
leaving them isn't worth a new repo dependency here.
"""
import logging

from ..domain.gateways import BillingGateway, CreditManager, DocumentStore
from ..domain.repositories import (CostHistoryRepo, EmailTokenRepo, JobRepo,
                                   PollStateRepo, ProfileRepo, SessionRepo,
                                   TailorHistoryRepo, UsageRepo, UserRepo,
                                   WaitlistRepo)
from ._dto import DeleteAccountCommand, DeleteAccountResult
from ._security import verify_password

log = logging.getLogger("jobwatch.application.delete_account")


class DeleteAccount:
    def __init__(self, users: UserRepo, sessions: SessionRepo,
                email_tokens: EmailTokenRepo, profiles: ProfileRepo,
                jobs: JobRepo, usage: UsageRepo,
                tailor_history: TailorHistoryRepo, poll_state: PollStateRepo,
                waitlist: WaitlistRepo, billing: BillingGateway,
                credit: CreditManager, files: DocumentStore,
                cost_history: CostHistoryRepo | None = None):
        self._users = users
        self._sessions = sessions
        self._email_tokens = email_tokens
        self._profiles = profiles
        self._jobs = jobs
        self._usage = usage
        self._tailor_history = tailor_history
        self._poll_state = poll_state
        self._waitlist = waitlist
        self._billing = billing
        self._credit = credit
        self._files = files
        self._cost_history = cost_history

    def execute(self, cmd: DeleteAccountCommand) -> DeleteAccountResult:
        user = self._users.get_user(cmd.user_id)
        if not user:
            return DeleteAccountResult(ok=False, reason="bad_password")
        # cmd.force (admin delete route only — see the Command's docstring)
        # skips the password check; every other caller must still verify it.
        if not cmd.force and not verify_password(user.password_hash, cmd.password):
            return DeleteAccountResult(ok=False, reason="bad_password")

        # a) filenames from both sources, before any row disappears
        filenames: set[str] = set()
        for entry in self._tailor_history.list_for_user(user.id):
            filenames.add(entry.filename)
            if entry.docx_filename:
                filenames.add(entry.docx_filename)
        for job in self._jobs.list_all_for_user(user.id):
            for f in (job.tailor_file, job.tailor_docx_file,
                     job.cover_file, job.cover_docx_file):
                if f:
                    filenames.add(f)

        # b) best-effort external cleanup — never abort deletion on failure
        if user.stripe_subscription_id:
            try:
                self._billing.cancel_subscription(user.stripe_subscription_id,
                                                  at_period_end=False)
            except Exception:
                log.exception("delete_account: stripe subscription cancel "
                              "failed for %s", user.id)
        if user.stripe_customer_id:
            try:
                self._billing.delete_customer(user.stripe_customer_id)
            except Exception:
                log.exception("delete_account: stripe customer delete "
                              "failed for %s", user.id)
        for key_hash in (user.openrouter_key_hash,
                         user.openrouter_premium_key_hash):
            if key_hash:
                try:
                    self._credit.delete_key(key_hash)
                except Exception:
                    log.exception("delete_account: openrouter key delete "
                                  "failed for %s", user.id)

        # c) files — one at a time so one bad path doesn't stop the rest
        for filename in filenames:
            try:
                self._files.delete(filename)
            except Exception:
                log.exception("delete_account: file delete failed for %s "
                              "(user %s)", filename, user.id)

        # d) rows — no cross-table transaction at this layer, see module
        # docstring; order matches the plan
        self._tailor_history.delete_for_user(user.id)
        self._jobs.delete_for_user(user.id)
        self._usage.delete_for_user(user.id)
        if self._cost_history is not None:
            self._cost_history.delete_for_user(user.id)
        self._profiles.delete_for_user(user.id)
        self._sessions.delete_user_sessions(user.id)
        self._email_tokens.delete_for_user(user.id)
        self._waitlist.remove(user.email)
        self._poll_state.delete_user_keys(user.id)
        self._users.delete(user.id)

        return DeleteAccountResult(ok=True)
