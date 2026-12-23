"""Draft search criteria + effort prompt from a plain-language interview —
logic from POST /api/criteria/interview. Onboarding, available to all tiers:
bump the monthly "onboard" quota (a generous anti-abuse cap), then delegate
to the AssistLLM gateway.
"""
import logging

from ..domain.gateways import AssistLLM
from ..domain.repositories import UsageRepo
from ._dto import InterviewCriteriaCommand, InterviewCriteriaResult

log = logging.getLogger("jobwatch.application.interview_criteria")


class InterviewCriteria:
    def __init__(self, usage: UsageRepo, assist_llm: AssistLLM):
        self._usage = usage
        self._assist_llm = assist_llm

    def execute(self, cmd: InterviewCriteriaCommand) -> InterviewCriteriaResult:
        if not self._usage.bump_usage_monthly(cmd.user_id, "onboard", cmd.limit):
            return InterviewCriteriaResult(ok=False, reason="quota")
        try:
            criteria, effort_prompt = self._assist_llm.interview_to_profile(
                cmd.answers, cmd.user_id)
        except Exception as e:
            log.exception("criteria interview failed for user %s", cmd.user_id)
            return InterviewCriteriaResult(ok=False, reason="llm_error", error=str(e))
        return InterviewCriteriaResult(ok=True, criteria=criteria, effort_prompt=effort_prompt)
