"""Poll one user: round-robin scrape their searches, score new + retry jobs,
notify above their threshold. From poller.py's former _poll_one/_poll_user.

No Command/Result DTO here (unlike the auth/profile use cases) — the input
is already a domain Profile entity (itself the "command"), the outcome is
entirely observable through JobRepo/PollStateRepo side effects, and callers
(RunPollCycle's ThreadPoolExecutor.map, PollUserNow) never branch on a
return value the way a route branches on e.g. LogInResult.reason.
"""
import dataclasses
import logging
import time
from datetime import datetime

from ..domain import fingerprint as fingerprint_helper
from ..domain import poll_skip
from ..domain.errors import CreditExhausted, RateLimited
from ..domain.gateways import Notifier, ScoringLLM, SearchRunner
from ..domain.repositories import JobRepo, PollStateRepo, ProfileRepo, UsageRepo
from . import _poll_state as ps
from .get_entitlement import GetEntitlement

log = logging.getLogger("jobwatch.application.poll_user")

# Cross-source dedupe window (JobRepo.has_recent_fingerprint) — a posting
# the user already has from one source, re-surfaced under a different
# source's id within this many days, is skipped rather than inserted again.
_FINGERPRINT_DEDUPE_DAYS = 14


class PollUser:
    def __init__(self, profiles: ProfileRepo, jobs: JobRepo, usage: UsageRepo,
                poll_state: PollStateRepo, notifier: Notifier,
                scoring: ScoringLLM, search_runner: SearchRunner,
                get_entitlement: GetEntitlement, jobs_per_poll_cap: int,
                scrape_sleep: float = 3.0, score_sleep: float = 3.5):
        self._profiles = profiles
        self._jobs = jobs
        self._usage = usage
        self._poll_state = poll_state
        self._notifier = notifier
        self._scoring = scoring
        self._search_runner = search_runner
        # Per-user evaluation caps come from the entitlement (tier): a monthly
        # cap ("score_month" — Free 30 / Basic 1500 / Premium 3000) plus a daily
        # safety cap ("score"). Resolved per poll from the user's stored tier.
        self._get_entitlement = get_entitlement
        self._jobs_per_poll_cap = jobs_per_poll_cap
        # be polite between scrape queries; 20 req/min limit -> >=3s between
        # scoring calls
        self._scrape_sleep = scrape_sleep
        self._score_sleep = score_sleep

    def execute(self, prof, honor_skip: bool = True, fresh_status: bool = False) -> None:
        """honor_skip=False lets an admin "run now" override the user's active
        skip window for this one run (PollUserNow); fresh_status=True resets
        their status dict first (also PollUserNow — a fresh click should not
        inherit a stale prior run's counters)."""
        user_id = prof.user_id
        lock = ps.user_lock(user_id)
        if not lock.acquire(blocking=False):
            log.info("user %s already being polled, skipping", user_id)
            return
        # Counter reset must happen under the lock: a second "run now" click
        # while a run is active would otherwise swap in a fresh idle dict
        # that /status reads while the live run keeps updating its old,
        # now-orphaned dict.
        if fresh_status:
            ps.STATUS[user_id] = dict(ps.IDLE_USER_STATUS)
            self._poll_state.set_user_status(user_id, ps.STATUS[user_id])
        st = ps.user_status(user_id)
        st["running"] = True
        # one user's scrape/score failure must not kill the cycle for
        # others, and must not leak into any other user's status
        try:
            self._poll_user(prof, honor_skip, st)
        except Exception as e:
            log.exception("poll failed for user %s", user_id)
            st["error"] = str(e)[:300]
        finally:
            st["running"] = False
            self._poll_state.set_user_status(user_id, st)
            # Stamp cadence clock: both the scheduled cycle's due-gate and a
            # manual "run now" reset the user's interval from here (a manual
            # run legitimately counts as a poll). See domain/poll_schedule.py.
            self._profiles.set_last_poll_at(user_id, ps.now())
            lock.release()

    def _skipping(self, user_id: str) -> bool:
        return poll_skip.is_skipped(
            self._profiles.get_poll_skip_until(user_id), datetime.now())

    def _poll_user(self, prof, honor_skip: bool, st: dict) -> None:
        user_id = prof.user_id
        who = prof.display_name or prof.email
        topic = prof.ntfy_topic
        action_token = prof.action_token

        new_jobs: list[dict] = []
        # Round-robin over the user's searches: each poll starts at the
        # persisted scrape_cursor and runs searches in order (wrapping)
        # until every search ran or the poll has collected
        # jobs_per_poll_cap new jobs. The cursor is persisted after every
        # completed search, so the next poll — scheduled, after a crash, or
        # after a mid-cycle pause — picks up at the first search this one
        # didn't finish. With more results requested than the cap,
        # successive polls sweep through the whole search list in cap-sized
        # slices instead of starving the searches at the end of the list.
        searches = prof.searches()
        n = len(searches)
        cursor = int(prof.scrape_cursor or 0) % n
        for k in range(n):
            i = (cursor + k) % n
            search = searches[i]
            if honor_skip and self._skipping(user_id):
                log.info("user %s started skipping mid-cycle, stopping their poll", who)
                st["phase"] = ""
                self._poll_state.set_user_status(user_id, st)
                return
            st["phase"] = f"searching {search.search_term!r}"
            self._poll_state.set_user_status(user_id, st)
            # search_runner already filters out jobs this user has seen
            # (JobRepo.is_seen), whether served from the shared pool or
            # freshly scraped — JobRepo.insert_job's INSERT OR IGNORE is the
            # safety net.
            for job in self._search_runner.run_search(
                    who, dataclasses.asdict(search), user_id):
                # Cross-source dedupe: search_runner's own is_seen filtering
                # only catches the *same* "{site}:{id}" showing up twice —
                # it can't catch the same real-world posting arriving under
                # two different ids from two different configured sources.
                # Sources are merged in config.JOB_SOURCES order (official
                # API first), so whichever copy is checked first here wins;
                # every later duplicate within the window is skipped.
                fp = fingerprint_helper.compute(
                    job.get("company", ""), job.get("title", ""), job.get("location", ""))
                if self._jobs.has_recent_fingerprint(
                        user_id, fp, days=_FINGERPRINT_DEDUPE_DAYS):
                    continue
                job["fingerprint"] = fp
                self._jobs.insert_job(user_id, job)
                new_jobs.append(job)
                st["new_jobs"] += 1
            self._profiles.set_scrape_cursor(user_id, (i + 1) % n)
            self._poll_state.set_user_status(user_id, st)
            if len(new_jobs) >= self._jobs_per_poll_cap and k < n - 1:
                st["deferred_searches"] = n - 1 - k
                log.info("user %s: %d new jobs hit the %d/poll cap; %d searches "
                         "wait for the next poll", who, len(new_jobs),
                         self._jobs_per_poll_cap, st["deferred_searches"])
                break
            time.sleep(self._scrape_sleep)

        # list_unscored also returns the jobs just inserted above (score
        # still NULL) — exclude them or every new job gets scored twice.
        # list_unscored returns Job entities (repo Protocol), not the raw
        # dicts new_jobs holds; convert to the same dict shape so the
        # scoring/notify code below can treat every to-be-scored job
        # uniformly by key access, same as the original dict-rows code did.
        new_ids = {j["id"] for j in new_jobs}
        retry_jobs = [dataclasses.asdict(j) for j in self._jobs.list_unscored(user_id)
                     if j.id not in new_ids]
        to_score = new_jobs + retry_jobs
        log.info("user %s: %d new + %d retry jobs to score",
                 who, len(new_jobs), len(retry_jobs))
        if len(to_score) > self._jobs_per_poll_cap:
            st["deferred"] = len(to_score) - self._jobs_per_poll_cap
            to_score = to_score[:self._jobs_per_poll_cap]
            log.info("user %s: over the %d/poll cap, deferring %d scored-queue "
                     "jobs to the next cycle", who, self._jobs_per_poll_cap, st["deferred"])

        threshold = prof.notify_threshold
        has_resume = bool((prof.resume_md or "").strip())
        tailorable = bool(prof.tailor_resume) and has_resume
        coverable = bool(prof.cover_letter) and has_resume
        effort_prompt = prof.effort_prompt or \
            "Briefly estimate weekly workload and stress."
        limits = self._get_entitlement.execute(user_id).limits
        score_month_limit = limits["score_month"]
        score_daily_limit = limits["score"]
        # Scoring against the resume is a Basic/Premium capability — defensively
        # gate here too (save_profile also pins the flag off for Free), so a
        # stale/grandfathered flag never inflates a Free user's per-eval cost.
        use_resume = prof.score_with_resume and limits.get("score_with_resume")
        score_resume = (prof.resume_md or "") if use_resume else ""
        # Base off whatever "scored" already holds — 0 on a fresh cycle, or a
        # resumed cycle's carried-over count — so the phase label keeps
        # counting up through the same total (e.g. "47/200") instead of
        # restarting at "1/N" for just the jobs still left after a resume.
        base_scored = st["scored"]
        total = base_scored + len(to_score)
        for idx, job in enumerate(to_score, 1):
            if honor_skip and self._skipping(user_id):
                log.info("user %s started skipping mid-cycle, stopping their poll", who)
                st["phase"] = ""
                self._poll_state.set_user_status(user_id, st)
                return
            # Monthly evaluation cap (the headline per-tier plan limit) first,
            # then the daily safety cap.
            if not self._usage.bump_usage_monthly(user_id, "score", score_month_limit):
                log.info("user %s hit monthly evaluation cap (%d); %d jobs left "
                         "unscored until the 1st", who, score_month_limit,
                         len(to_score) - idx + 1)
                st["deferred"] += len(to_score) - idx + 1
                st["error"] = "monthly evaluation limit reached — resets on the 1st"
                break
            if not self._usage.bump_usage(user_id, "score", score_daily_limit):
                log.warning("user %s hit daily scoring safety cap (%d); %d jobs left unscored",
                           who, score_daily_limit, len(to_score) - idx + 1)
                st["deferred"] += len(to_score) - idx + 1
                break
            st["phase"] = f"scoring {base_scored + idx}/{total}"
            self._poll_state.set_user_status(user_id, st)
            try:
                result = self._scoring.score_job(
                    prof.criteria, effort_prompt, job, resume_md=score_resume,
                    user_id=user_id)
            except RateLimited as e:
                # Backend is saturated (e.g. free-tier daily cap) — retrying
                # every remaining job would just burn 4x backoff each. Leave
                # them unscored (score NULL) for the next cycle.
                log.warning("user %s: scoring rate-limited (%s); leaving %d jobs "
                           "for next cycle", who, e, len(to_score) - idx + 1)
                st["deferred"] += len(to_score) - idx + 1
                break
            except CreditExhausted as e:
                # Their per-user OpenRouter credit cap is spent for the
                # month; scoring has no fallback (see scoring_llm.py), so
                # there's no point retrying every remaining job this cycle —
                # a single 402 probe already told us. Leave them unscored;
                # every future cycle retries with one cheap probe until the
                # cap resets (OpenRouter's own monthly limit_reset).
                log.info("user %s: OpenRouter credit cap exhausted (%s); "
                         "leaving %d jobs for next cycle", who, e,
                         len(to_score) - idx + 1)
                st["deferred"] += len(to_score) - idx + 1
                st["error"] = "monthly LLM budget reached — scoring resumes on the 1st"
                break
            self._jobs.set_score(user_id, job["id"], result.fit_pct,
                                 result.rationale, result.effort)
            st["scored"] += 1
            if result.fit_pct >= threshold and topic and not job.get("notified"):
                if self._notifier.send_job_alert(
                        topic, job, result.fit_pct, result.rationale, result.effort,
                        tailorable=tailorable, action_token=action_token,
                        coverable=coverable):
                    self._jobs.mark_notified(user_id, job["id"])
                    st["notified"] += 1
            self._poll_state.set_user_status(user_id, st)
            time.sleep(self._score_sleep)
