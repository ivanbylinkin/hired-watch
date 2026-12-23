"""GET /'s data assembly: the user's filtered job list, tailor/cover
eligibility flags, and generated-file history. From app.py's former
dashboard route body.

The "fresh" flag/filter, sorting (ui.is_fresh/ui.sort_jobs), and the actual
HTML render (ui.render_dashboard) all stay in the route — they're pure
presentation formatting with no repo access, same reasoning as
_dto.py's note on why request-shape validation stays there too.
"""
import dataclasses

from ..domain.repositories import JobRepo, ProfileRepo, TailorHistoryRepo
from ._dto import GetDashboardCommand, GetDashboardResult


class GetDashboard:
    def __init__(self, jobs: JobRepo, profiles: ProfileRepo,
                history: TailorHistoryRepo):
        self._jobs = jobs
        self._profiles = profiles
        self._history = history

    def execute(self, cmd: GetDashboardCommand) -> GetDashboardResult:
        jobs = [dataclasses.asdict(j) for j in self._jobs.list_jobs(
            cmd.user_id, min_score=cmd.min_fit, q=cmd.q,
            tailored_only=cmd.tailored_only)]

        prof = self._profiles.get_profile(cmd.user_id)
        has_resume = bool((prof.resume_md if prof else "").strip())
        tailorable = bool(prof and prof.tailor_resume) and has_resume
        coverable = bool(prof and prof.cover_letter) and has_resume
        needs_setup = not (prof.criteria if prof else "").strip()

        raw_history = self._history.get_tailor_history(
            cmd.user_id, [j["id"] for j in jobs])
        history = {jid: [dataclasses.asdict(e) for e in entries]
                  for jid, entries in raw_history.items()}

        return GetDashboardResult(jobs=jobs, tailorable=tailorable,
                                  coverable=coverable, history=history,
                                  needs_setup=needs_setup)
