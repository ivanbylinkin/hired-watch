"""Persist a user's master resume markdown — logic from PUT /api/resume.

60k char cap, mirrored by infrastructure/assist_llm.py's RESUME_MAX_CHARS and
profile_routes.py's MAX_RESUME_CHARS — matches the resume_md column, which
has no cap of its own. The cap is generous on purpose: this holds a full
background dossier, not just a one-page resume.
"""
from ..domain.repositories import ProfileRepo
from ._dto import SaveResumeCommand, SaveResumeResult

_MAX_RESUME_CHARS = 60_000


class SaveResume:
    def __init__(self, profiles: ProfileRepo):
        self._profiles = profiles

    def execute(self, cmd: SaveResumeCommand) -> SaveResumeResult:
        if len(cmd.markdown) > _MAX_RESUME_CHARS:
            return SaveResumeResult(ok=False, error="too_large")
        self._profiles.save_resume_md(cmd.user_id, cmd.markdown)
        return SaveResumeResult(ok=True)
