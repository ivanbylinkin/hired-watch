"""Small value types — only where they earn their keep.

Most job/profile fields (email, criteria, resume markdown, filenames...) are
plain strings with no invariant a wrapper type would enforce beyond what's
already validated at the edges (app.py's pydantic models, scrape.py's
normalization), so they stay bare `str` on the entities in entities.py. A
`JobId`/`UserId` wrapper was considered and skipped for the same reason: the
"{site}:{hash}" / "{user_id}.{secret}" shapes are already constructed and
validated at their one call site each (scrape._job_id, auth.new_action_token)
and every repo method already scopes by (user_id, job_id) as two plain
strings — a wrapper would just be a str with extra ceremony, not a new
invariant.
"""
from dataclasses import dataclass


@dataclass
class Score:
    """One scoring result, as score.score_job returns it: fit_pct clamped to
    0-100 (or -1 on scoring failure — see score._parse/score_job), a one-line
    rationale, and a free-text effort/lifestyle estimate. `effort` is always
    a string (never None) — score.py returns "" rather than omitting it.
    """
    fit_pct: int
    rationale: str
    effort: str = ""

    @property
    def failed(self) -> bool:
        """True if scoring itself errored (score.score_job's -1 sentinel)."""
        return self.fit_pct < 0
