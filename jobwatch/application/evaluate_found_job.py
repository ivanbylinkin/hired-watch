"""Evaluate a job the user found themselves (LinkedIn/Indeed URL or pasted
description) against their normal criteria, right now, synchronously.

Reuses the exact scoring path the poller uses (ScoringLLM.score_job) and
persists the posting through JobRepo.insert_job so it also shows up in the
user's normal dashboard afterward — the only new pieces are fetching a single
posting by URL (infrastructure/job_url_fetch.py, injected here as callables so
the application layer stays infra-free) and the synchronous orchestration.

Tailoring / cover-letter generation are NOT done here — they're slow and
already have background use cases (TailorResume / GenerateCoverLetter); the
route schedules those after this returns, same as the /tailor and /cover
endpoints do.
"""
import logging
from typing import Callable

from ..domain import fingerprint as fingerprint_helper
from ..domain.gateways import ScoringLLM
from ..domain.repositories import JobRepo, ProfileRepo

log = logging.getLogger("jobwatch.application.evaluate_found_job")

_DEFAULT_EFFORT_PROMPT = "Briefly estimate weekly workload and stress."


class EvaluateResult:
    """What POST /found needs to render: either a scored job, or a request to
    paste the description because the URL couldn't be resolved."""

    def __init__(self, needs_paste: bool = False, site: str = "",
                 job=None, fit_pct: int = 0, rationale: str = "",
                 effort: str = ""):
        self.needs_paste = needs_paste
        self.site = site          # source name for the "couldn't fetch" message
        self.job = job            # domain.entities.Job (with score set)
        self.fit_pct = fit_pct
        self.rationale = rationale
        self.effort = effort


class EvaluateFoundJob:
    def __init__(self, profiles: ProfileRepo, jobs: JobRepo, scoring: ScoringLLM,
                 fetch_by_url: Callable[[str], dict | None],
                 job_from_pasted: Callable[..., dict],
                 parse_url: Callable[[str], tuple[str, str] | None]):
        self._profiles = profiles
        self._jobs = jobs
        self._scoring = scoring
        self._fetch_by_url = fetch_by_url
        self._job_from_pasted = job_from_pasted
        self._parse_url = parse_url

    def execute(self, user_id: str, url: str = "", pasted_text: str = "",
                title: str = "", company: str = "",
                location: str = "") -> EvaluateResult:
        prof = self._profiles.get_profile(user_id)
        if prof is None:
            raise ValueError("no profile — set up your criteria first")

        # Build the posting dict. A pasted description always wins (the user
        # supplies it precisely because the fetch failed or they prefer to);
        # otherwise try to fetch the exact posting from the URL.
        if pasted_text and pasted_text.strip():
            job = self._job_from_pasted(pasted_text, url, title, company, location)
        else:
            job = self._fetch_by_url(url) if url else None
            if job is None:
                # URL unrecognized or posting unresolvable — ask the user to
                # paste the description; surface the source name for the copy.
                parsed = self._parse_url(url) if url else None
                return EvaluateResult(needs_paste=True,
                                      site=parsed[0] if parsed else "")

        # Persist so it lands in the normal dashboard (INSERT OR IGNORE, so a
        # re-submit of the same posting is a no-op). Fingerprint mirrors the
        # poller so a later scrape of the same job dedupes against this row.
        job["fingerprint"] = fingerprint_helper.compute(
            job.get("company", ""), job.get("title", ""), job.get("location", ""))
        self._jobs.insert_job(user_id, job)

        effort_prompt = prof.effort_prompt or _DEFAULT_EFFORT_PROMPT
        score_resume = (prof.resume_md or "") if prof.score_with_resume else ""
        result = self._scoring.score_job(
            prof.criteria, effort_prompt, job, resume_md=score_resume,
            user_id=user_id)
        self._jobs.set_score(user_id, job["id"], result.fit_pct,
                             result.rationale, result.effort)
        log.info("user %s evaluated found job %s -> %d%%",
                 user_id, job["id"], result.fit_pct)

        return EvaluateResult(
            needs_paste=False, job=self._jobs.get_job(user_id, job["id"]),
            fit_pct=result.fit_pct, rationale=result.rationale,
            effort=result.effort)
