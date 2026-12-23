"""Write a cover letter for one job in the background: LLM generation +
PDF/DOCX rendering via the injected gateway, status/history bookkeeping, and
the "ready"/"failed" ntfy push. From app.py's former _run_cover — the
function POST /cover/{job_id} schedules with BackgroundTasks.

Same split as tailor_resume.py: the route keeps the synchronous pre-flight
checks (unknown job, cover letters disabled, no resume saved, already in
progress, daily quota) since those decide the immediate HTTP response; this
use case is only the part that used to run after background.add_task.
"""
import dataclasses
import logging

from ..domain.entities import Job
from ..domain.gateways import CoverLetterLLM, DocumentStore, Notifier
from ..domain.repositories import JobRepo, TailorHistoryRepo

log = logging.getLogger("jobwatch.application.generate_cover_letter")


class GenerateCoverLetter:
    def __init__(self, jobs: JobRepo, history: TailorHistoryRepo,
                notifier: Notifier, cover_llm: CoverLetterLLM,
                docstore: DocumentStore):
        self._jobs = jobs
        self._history = history
        self._notifier = notifier
        self._cover_llm = cover_llm
        self._docstore = docstore

    def execute(self, user_id: str, job: Job, resume_md: str,
               ntfy_topic: str, action_token: str, cover_context: str = "") -> None:
        job_dict = dataclasses.asdict(job)
        try:
            pdf_path, docx_path, summary = self._cover_llm.write_cover_letter(
                job_dict, resume_md, user_id, cover_context)
        except Exception as e:
            # never leave the job stuck in 'requested' — that blocks retries
            log.exception("cover letter crashed for %s", job.id)
            pdf_path, docx_path, summary = None, None, f"Cover letter crashed: {e}"

        if pdf_path:
            # Durable-store push before recording filenames — see the same
            # step in tailor_resume.py for why it precedes set_*_status.
            self._docstore.sync_from_local(pdf_path.name)
            self._jobs.set_cover_status(
                user_id, job.id, "done", filename=pdf_path.name,
                docx_filename=docx_path.name if docx_path else None)
            self._history.add_tailor_result(
                user_id, job.id, pdf_path.name,
                docx_path.name if docx_path else None, kind="cover")
            app_base = self._notifier.app_base_configured()
            attach = self._notifier.pdf_url(pdf_path.name, action_token) \
                if app_base else None
            self._notifier.send_simple(
                ntfy_topic,
                f"Cover letter ready: {job.company}",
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
                    f"Editable cover letter (docx): {job.company}",
                    "Word version of the cover letter.",
                    attach_url=self._notifier.docx_url(docx_path.name, action_token),
                    attach_name=docx_path.name,
                )
        else:
            self._jobs.set_cover_status(user_id, job.id, "failed")
            self._notifier.send_simple(
                ntfy_topic, f"Cover letter FAILED: {job.company}", summary,
                click_url=job.url)
