"""Build the exportable snapshot of a user's account: profile, jobs, tailor
history, and usage counts as a JSON-safe dict, plus the list of tailored
filenames the presentation layer should bundle into the zip (actual zip
assembly — reading those files off disk, streaming the response — is
presentation-layer IO, not application logic).

The "account" section is built field-by-field rather than
dataclasses.asdict(user) specifically so password_hash/openrouter_key/
openrouter_key_hash/action_token can never leak into an export even if the
User entity gains more fields later — there's no dict to remember to strip
keys from. profiles/jobs/tailor_history/usage carry no such secrets, so
those sections use asdict directly.

Rate-limited to DAILY_LIMIT/day via the same usage.bump_usage counter every
other quota uses (kind="export") — a fixed constant, not an env-configurable
entitlement, since exporting your own data isn't a paid-tier feature, just
an abuse/cost backstop against someone scripting repeated exports.
"""
import dataclasses

from ..domain.repositories import (JobRepo, ProfileRepo, TailorHistoryRepo,
                                   UsageRepo, UserRepo)
from ._dto import ExportAccountCommand, ExportAccountResult

DAILY_LIMIT = 2


class ExportAccount:
    def __init__(self, users: UserRepo, profiles: ProfileRepo, jobs: JobRepo,
                tailor_history: TailorHistoryRepo, usage: UsageRepo):
        self._users = users
        self._profiles = profiles
        self._jobs = jobs
        self._tailor_history = tailor_history
        self._usage = usage

    def execute(self, cmd: ExportAccountCommand) -> ExportAccountResult:
        if not self._usage.bump_usage(cmd.user_id, "export", DAILY_LIMIT):
            return ExportAccountResult(ok=False, reason="quota")

        user = self._users.get_user(cmd.user_id)
        if not user:
            return ExportAccountResult(ok=False, reason="not_found")

        profile = self._profiles.get_profile(cmd.user_id)
        jobs = self._jobs.list_all_for_user(cmd.user_id)
        history = self._tailor_history.list_for_user(cmd.user_id)
        usage_records = self._usage.list_for_user(cmd.user_id)

        filenames: set[str] = set()
        for entry in history:
            filenames.add(entry.filename)
            if entry.docx_filename:
                filenames.add(entry.docx_filename)
        for job in jobs:
            for f in (job.tailor_file, job.tailor_docx_file,
                     job.cover_file, job.cover_docx_file):
                if f:
                    filenames.add(f)

        profile_dict = dataclasses.asdict(profile) if profile else None
        if profile_dict:
            # these four are populated only via the users-JOIN on
            # list_pollable_profiles, never on plain get_profile — always
            # empty here — but drop them explicitly rather than relying on
            # that, since one of them (action_token) is a real credential.
            for k in ("email", "display_name", "ntfy_topic", "action_token"):
                profile_dict.pop(k, None)

        data = {
            "account": {
                "id": user.id,
                "email": user.email,
                "display_name": user.display_name,
                "created_at": user.created_at,
                "email_confirmed_at": user.email_confirmed_at,
                "plan": user.plan,
            },
            "profile": profile_dict,
            "jobs": [dataclasses.asdict(j) for j in jobs],
            "tailor_history": [dataclasses.asdict(h) for h in history],
            "usage": [dataclasses.asdict(u) for u in usage_records],
        }
        return ExportAccountResult(ok=True, data=data, filenames=sorted(filenames))
