"""One-time rescore of stored Indeed posts tagged remote (site='indeed', remote=1).

Fixes scores produced before the scoring-prompt change that told the LLM to
ignore the remote flag — remote-tagged Indeed jobs whose description never
restated "remote" were mis-scored as onsite and disqualified.

Dry-run by default (prints per-user counts, writes nothing). Pass --apply to
re-score and UPDATE. Respects the same score_job path the poller uses, so the
per-user daily LLM budget still applies via the shared key upstream.

    python -m scripts.rescore_remote_indeed            # dry run
    python -m scripts.rescore_remote_indeed --apply     # do it
"""
import sys
import time

from jobwatch.container import wiring
from jobwatch.infrastructure.sqlite.connection import conn

SLEEP = 0.5  # be gentle on the scoring backend, same order as poll's score_sleep

# score_job reads these keys off the job dict (see scoring_llm._posting_text)
COLS = ("id, site, title, company, location, remote, url, salary_text, "
        "description, date_posted")


def affected(user_id: str) -> list[dict]:
    with conn() as c:
        return [dict(r) for r in c.execute(
            f"SELECT {COLS} FROM jobs "
            "WHERE user_id=? AND site='indeed' AND remote=1",
            (user_id,)).fetchall()]


def main(apply: bool):
    users = wiring.profiles.list_pollable_profiles(include_paused=True)
    total = 0
    for prof in users:  # Profile entities, not dicts
        user_id = prof.user_id
        if not (prof.criteria or "").strip():
            continue
        jobs = affected(user_id)
        if not jobs:
            continue
        total += len(jobs)
        print(f"user {user_id}: {len(jobs)} remote-tagged Indeed jobs"
              f"{' — rescoring' if apply else ''}")
        if not apply:
            continue
        effort_prompt = prof.effort_prompt or \
            "Briefly estimate weekly workload and stress."
        score_resume = (prof.resume_md or "") if prof.score_with_resume else ""
        for job in jobs:
            try:
                res = wiring._scoring.score_job(
                    prof.criteria, effort_prompt, job,
                    resume_md=score_resume, user_id=user_id)
            except Exception as e:  # noqa: BLE001 — one-off script, keep going
                print(f"  {job['id']}: scoring error {e!r}, skipped")
                continue
            if res.fit_pct < 0:
                print(f"  {job['id']}: scoring failed ({res.rationale}), left as-is")
                continue
            wiring._jobs.set_score(user_id, job["id"], res.fit_pct,
                                   res.rationale, res.effort)
            print(f"  {job['id']}: -> {res.fit_pct}")
            time.sleep(SLEEP)

    verb = "rescored" if apply else "would rescore (dry run — pass --apply)"
    print(f"\n{verb}: {total} jobs across {len(users)} profiled users")


if __name__ == "__main__":
    main(apply="--apply" in sys.argv)
