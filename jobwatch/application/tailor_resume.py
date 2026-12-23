"""Generate a tailored resume for one job in the background: page-budget
lookup, LLM generation + PDF/DOCX rendering via the injected tailoring
gateway, status/history bookkeeping, and the "ready"/"failed" ntfy push.
From app.py's former _run_tailor — the function POST /tailor/{job_id}
schedules with BackgroundTasks so a slow LLM call never blocks the request.

The route keeps the synchronous pre-flight checks (unknown job, tailoring
disabled in settings, no resume saved, already in progress, daily quota) —
those decide the HTTP response the caller gets immediately, which this
use case (running in the background, its return value discarded by
BackgroundTasks) has no way to report back. See jobwatch/app.py's
tailor_endpoint for the part that stayed there, same split as
poll_user.py's module docstring describes for PollUser.
"""
import dataclasses
import logging

from ..domain.entities import Job
from ..domain.gateways import DocumentStore, Notifier, TailoringLLM
from ..domain.repositories import JobRepo, ProfileRepo, TailorHistoryRepo

log = logging.getLogger("jobwatch.application.tailor_resume")


class TailorResume:
    def __init__(self, jobs: JobRepo, profiles: ProfileRepo,
                history: TailorHistoryRepo, notifier: Notifier,
                tailoring: TailoringLLM, docstore: DocumentStore):
        self._jobs = jobs
        self._profiles = profiles
        self._history = history
        self._notifier = notifier
        self._tailoring = tailoring
        self._docstore = docstore

    def execute(self, user_id: str, job: Job, resume_md: str,
               ntfy_topic: str, action_token: str) -> None:
        prof = self._profiles.get_profile(user_id)
        max_pages = prof.max_resume_pages if prof else 1
        job_dict = dataclasses.asdict(job)
        try:
            pdf_path, docx_path, summary = self._tailoring.tailor_resume(
                job_dict, resume_md, user_id, max_pages)
        except Exception as e:
            # never leave the job stuck in 'requested' — that blocks retries
            log.exception("tailor crashed for %s", job.id)
            pdf_path, docx_path, summary = None, None, f"Tailoring crashed: {e}"

        if pdf_path:
            # Push the rendered files to durable storage before we record the
            # filenames — a serve request could arrive the instant the push
            # notification lands. sync_from_local uploads every sibling of the
            # stub (.md/.pdf/.docx); it's a no-op on the local backend.
            self._docstore.sync_from_local(pdf_path.name)
            self._jobs.set_tailor_status(
                user_id, job.id, "done", filename=pdf_path.name,
                docx_filename=docx_path.name if docx_path else None)
            self._history.add_tailor_result(
                user_id, job.id, pdf_path.name,
                docx_path.name if docx_path else None)
            app_base = self._notifier.app_base_configured()
            attach = self._notifier.pdf_url(pdf_path.name, action_token) \
                if app_base else None
            self._notifier.send_simple(
                ntfy_topic,
                f"Resume ready: {job.company}",
                f"{summary}\n\nApply here: {job.url}",
                click_url=job.url,
                attach_url=attach,
                attach_name=pdf_path.name,
                actions=[{"action": "view", "label": "Edit online",
                         "url": self._notifier.edit_url(pdf_path.name, action_token)}]
                if app_base else None,
            )
            # ntfy allows a single Attach header per message, so the editable
            # docx goes out as its own notification instead of a body link.
            if docx_path and app_base:
                self._notifier.send_simple(
                    ntfy_topic,
                    f"Editable resume (docx): {job.company}",
                    "Word version of the tailored resume.",
                    attach_url=self._notifier.docx_url(docx_path.name, action_token),
                    attach_name=docx_path.name,
                )
        else:
            self._jobs.set_tailor_status(user_id, job.id, "failed")
            self._notifier.send_simple(
                ntfy_topic, f"Tailoring FAILED: {job.company}", summary,
                click_url=job.url)
