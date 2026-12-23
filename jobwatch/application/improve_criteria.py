"""Rewrite a user's rough job-search notes into structured criteria —
logic from POST /api/criteria/improve. Thin: bump the monthly "improve" quota
(the Premium-only "Improve With AI" assist), then delegate to the AssistLLM
gateway.
"""
import logging

from ..domain.gateways import AssistLLM
from ..domain.repositories import UsageRepo
from ._dto import ImproveCriteriaCommand, ImproveCriteriaResult

log = logging.getLogger("jobwatch.application.improve_criteria")


class ImproveCriteria:
    def __init__(self, usage: UsageRepo, assist_llm: AssistLLM):
        self._usage = usage
        self._assist_llm = assist_llm

    def execute(self, cmd: ImproveCriteriaCommand) -> ImproveCriteriaResult:
        if not self._usage.bump_usage_monthly(cmd.user_id, "improve", cmd.limit):
            return ImproveCriteriaResult(ok=False, reason="quota")
        try:
            criteria = self._assist_llm.improve_criteria(cmd.criteria, cmd.user_id)
        except Exception as e:
            log.exception("criteria improve failed for user %s", cmd.user_id)
            return ImproveCriteriaResult(ok=False, reason="llm_error", error=str(e))
        return ImproveCriteriaResult(ok=True, criteria=criteria)
