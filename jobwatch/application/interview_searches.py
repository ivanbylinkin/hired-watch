"""Draft a few job-board search rows from a plain-language interview —
logic from POST /api/searches/interview. For users unsure what to type into
the search fields (or how many results to ask for): a handful of questions,
run through the AssistLLM gateway, become ready-to-tweak searches. Onboarding,
available to all tiers: bump the monthly "onboard" quota (a generous anti-abuse
cap), then delegate.
"""
import logging

from ..domain.gateways import AssistLLM
from ..domain.repositories import UsageRepo
from ._dto import InterviewSearchesCommand, InterviewSearchesResult

log = logging.getLogger("jobwatch.application.interview_searches")


class InterviewSearches:
    def __init__(self, usage: UsageRepo, assist_llm: AssistLLM):
        self._usage = usage
        self._assist_llm = assist_llm

    def execute(self, cmd: InterviewSearchesCommand) -> InterviewSearchesResult:
        if not self._usage.bump_usage_monthly(cmd.user_id, "onboard", cmd.limit):
            return InterviewSearchesResult(ok=False, reason="quota")
        try:
            searches = self._assist_llm.interview_to_searches(
                cmd.answers, cmd.user_id)
        except Exception as e:
            log.exception("searches interview failed for user %s", cmd.user_id)
            return InterviewSearchesResult(ok=False, reason="llm_error", error=str(e))
        return InterviewSearchesResult(ok=True, searches=searches)
