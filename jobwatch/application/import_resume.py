"""Convert an uploaded PDF/DOCX resume into Markdown for the client to
review — logic from POST /api/resume/upload. Never auto-saves; the result
only ever lands in the client's JS, same as before this moved out (the user
still has to hit Save through SaveResume).
"""
from ..domain.errors import InvalidInput
from ..domain.gateways import ResumeConverter
from ..domain.repositories import ProfileRepo, UsageRepo
from ._dto import ImportResumeCommand, ImportResumeResult


class ImportResume:
    def __init__(self, profiles: ProfileRepo, usage: UsageRepo,
                converter: ResumeConverter):
        # profiles isn't read/written here today (the import result is
        # returned for client-side review, not persisted) — kept as a
        # constructor dep for parity with save_profile/save_resume, and so a
        # future direct-save variant of this use case doesn't need rewiring.
        self._profiles = profiles
        self._usage = usage
        self._converter = converter

    def execute(self, cmd: ImportResumeCommand) -> ImportResumeResult:
        if not self._usage.bump_usage_monthly(cmd.user_id, "upload", cmd.limit):
            return ImportResumeResult(ok=False, reason="quota")
        try:
            text = self._converter.extract_text(cmd.filename, cmd.data)
        except InvalidInput as e:
            return ImportResumeResult(ok=False, reason="bad_file", error=str(e))
        md, note = self._converter.to_markdown(text, cmd.user_id)
        return ImportResumeResult(ok=True, markdown=md, note=note)
