"""Draft a master resume markdown from a plain-language interview — logic
from POST /api/resume/interview. Onboarding, available to all tiers: bump the
monthly "onboard" quota (a generous anti-abuse cap), then delegate to the
AssistLLM gateway.
"""
import logging

from ..domain.gateways import AssistLLM
from ..domain.repositories import UsageRepo
from ._dto import InterviewResumeCommand, InterviewResumeResult

log = logging.getLogger("jobwatch.application.interview_resume")


class InterviewResume:
    def __init__(self, usage: UsageRepo, assist_llm: AssistLLM):
        self._usage = usage
        self._assist_llm = assist_llm

    def execute(self, cmd: InterviewResumeCommand) -> InterviewResumeResult:
        if not self._usage.bump_usage_monthly(cmd.user_id, "onboard", cmd.limit):
            return InterviewResumeResult(ok=False, reason="quota")
        try:
            markdown = self._assist_llm.interview_to_resume(cmd.answers, cmd.user_id)
        except Exception as e:
            log.exception("resume interview failed for user %s", cmd.user_id)
            return InterviewResumeResult(ok=False, reason="llm_error", error=str(e))
        return InterviewResumeResult(ok=True, markdown=markdown)
