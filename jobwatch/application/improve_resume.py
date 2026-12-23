"""Rewrite a user's master resume markdown — logic from POST
/api/resume/improve. Thin: bump the monthly "improve" quota (the real,
Premium-only "Improve With AI" assist), then delegate to the AssistLLM
gateway.
"""
import logging

from ..domain.gateways import AssistLLM
from ..domain.repositories import UsageRepo
from ._dto import ImproveResumeCommand, ImproveResumeResult

log = logging.getLogger("jobwatch.application.improve_resume")


class ImproveResume:
    def __init__(self, usage: UsageRepo, assist_llm: AssistLLM):
        self._usage = usage
        self._assist_llm = assist_llm

    def execute(self, cmd: ImproveResumeCommand) -> ImproveResumeResult:
        if not self._usage.bump_usage_monthly(cmd.user_id, "improve", cmd.limit):
            return ImproveResumeResult(ok=False, reason="quota")
        try:
            markdown = self._assist_llm.improve_resume(cmd.markdown, cmd.user_id)
        except Exception as e:
            log.exception("resume improve failed for user %s", cmd.user_id)
            return ImproveResumeResult(ok=False, reason="llm_error", error=str(e))
        return ImproveResumeResult(ok=True, markdown=markdown)
