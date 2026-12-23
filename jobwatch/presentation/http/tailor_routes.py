"""Tailor/cover-letter generation, PDF/DOCX serving, and the on-site
document editor. All six routes resolve the acting user through
_shared._actor (session cookie for the web UI, or ?at= action token for
ntfy notification buttons).
"""
import logging
from pathlib import Path

import sentry_sdk
from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse

from ... import application
from ...container import config, wiring
from ..html import editor_ui, templates
from ._shared import _actor, require_feature

router = APIRouter()
log = logging.getLogger("jobwatch.presentation.tailor_routes")

OUTPUT_DIR = config.TAILOR_OUTPUT_DIR


def _run_tailor(user_id: str, job, resume_md: str, ntfy_topic: str,
                action_token: str) -> None:
    """Background-task wrapper around TailorResume.execute — that use case
    already catches its own LLM/render failures internally (see
    application/tailor_resume.py), so this is a last-resort net for
    anything that escapes it (a bug in the use case itself). sentry_sdk
    no-ops when SENTRY_DSN is unset.
    """
    try:
        wiring.tailor_resume.execute(user_id, job, resume_md, ntfy_topic, action_token)
    except Exception as e:
        log.exception("tailor background task crashed for %s", job.id)
        sentry_sdk.capture_exception(e)


def _run_cover(user_id: str, job, resume_md: str, ntfy_topic: str,
              action_token: str, cover_context: str = "") -> None:
    """Same as _run_tailor, for GenerateCoverLetter.execute."""
    try:
        wiring.generate_cover_letter.execute(
            user_id, job, resume_md, ntfy_topic, action_token, cover_context)
    except Exception as e:
        log.exception("cover letter background task crashed for %s", job.id)
        sentry_sdk.capture_exception(e)


@router.post("/tailor/{job_id}", response_class=PlainTextResponse)
def tailor_endpoint(job_id: str, background: BackgroundTasks,
                    request: Request, at: str = ""):
    """Target of the ntfy 'Tailor resume' button and the dashboard button.

    These pre-flight checks stay here (rather than inside the tailor_resume
    use case) because they decide the HTTP response this request gets
    immediately; the actual generation is slow (an LLM call + pandoc/
    weasyprint render), so it runs in the background afterward, same as
    before this moved out — see application/tailor_resume.py's docstring.
    """
    user = _actor(request, at)
    entitlement = wiring.get_entitlement.execute(user["id"])
    gate = require_feature(entitlement, "tailor")
    if gate:
        return gate
    job = wiring.jobs.get_job(user["id"], job_id)
    if not job:
        raise HTTPException(404, "unknown job")
    prof = wiring.profiles.get_profile(user["id"])
    if not prof or not prof.tailor_resume:
        raise HTTPException(400, "tailoring is disabled in your settings")
    resume_md = prof.resume_md or ""
    if not resume_md.strip():
        raise HTTPException(400, "no resume saved — add one in Settings › Resume")
    if job.tailor_status == "requested":
        return "already in progress"
    if not wiring.usage.bump_usage_monthly(
            user["id"], "tailor", entitlement.limits["tailor"]):
        raise HTTPException(
            429, "monthly document limit reached (tailored resumes + cover "
            "letters share one budget) — resets on the 1st")
    wiring.jobs.set_tailor_status(user["id"], job_id, "requested")
    wiring.notifier.send_simple(
        user["ntfy_topic"], f"Tailoring resume: {job.company}",
        "Started — you'll get another notification when the PDF "
        "is ready.", click_url=job.url)
    background.add_task(_run_tailor, user["id"], job, resume_md,
                        user["ntfy_topic"], user["action_token"])
    return "tailoring started — you'll get a notification with the PDF"


@router.post("/cover/{job_id}", response_class=PlainTextResponse)
def cover_endpoint(job_id: str, background: BackgroundTasks,
                   request: Request, at: str = ""):
    """Target of the ntfy 'Cover letter' button and the dashboard button.
    Same split as tailor_endpoint above."""
    user = _actor(request, at)
    entitlement = wiring.get_entitlement.execute(user["id"])
    gate = require_feature(entitlement, "cover")
    if gate:
        return gate
    job = wiring.jobs.get_job(user["id"], job_id)
    if not job:
        raise HTTPException(404, "unknown job")
    prof = wiring.profiles.get_profile(user["id"])
    if not prof or not prof.cover_letter:
        raise HTTPException(400, "cover letters are disabled in your settings")
    resume_md = prof.resume_md or ""
    if not resume_md.strip():
        raise HTTPException(400, "no resume saved — add one in Settings › Resume")
    if job.cover_status == "requested":
        return "already in progress"
    # Cover letters share the tailor monthly counter (one combined doc budget);
    # the require_feature("cover") gate above already enforced the capability.
    if not wiring.usage.bump_usage_monthly(
            user["id"], "tailor", entitlement.limits["tailor"]):
        raise HTTPException(
            429, "monthly document limit reached (tailored resumes + cover "
            "letters share one budget) — resets on the 1st")
    wiring.jobs.set_cover_status(user["id"], job_id, "requested")
    wiring.notifier.send_simple(
        user["ntfy_topic"], f"Writing cover letter: {job.company}",
        "Started — you'll get another notification when the PDF "
        "is ready.", click_url=job.url)
    background.add_task(_run_cover, user["id"], job,
                        resume_md, user["ntfy_topic"], user["action_token"],
                        prof.cover_context)
    return "cover letter started — you'll get a notification with the PDF"


@router.get("/pdf/{name}")
def serve_pdf(request: Request, name: str, at: str = ""):
    user = _actor(request, at)
    if "/" in name or ".." in name:
        raise HTTPException(400, "bad name")
    if wiring.tailor_history.pdf_owner(name) != user["id"]:
        raise HTTPException(404, "not found")
    if not wiring.docstore.ensure_local(name):  # pull from R2 if not cached
        raise HTTPException(404, "not found")
    path = OUTPUT_DIR / name
    return FileResponse(path, media_type="application/pdf", filename=name)


@router.get("/docx/{name}")
def serve_docx(request: Request, name: str, at: str = ""):
    user = _actor(request, at)
    if "/" in name or ".." in name:
        raise HTTPException(400, "bad name")
    if wiring.tailor_history.docx_owner(name) != user["id"]:
        raise HTTPException(404, "not found")
    if not wiring.docstore.ensure_local(name):  # pull from R2 if not cached
        raise HTTPException(404, "not found")
    path = OUTPUT_DIR / name
    return FileResponse(
        path,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        filename=name)


# ==================================================== on-site doc editor
#
# MAX_EDIT_CHARS lives on RerenderDocument (application/rerender_document.py)
# now — its route reads a raw request body, not a validated pydantic model,
# so the cap has to be re-checked wherever the body is actually read, same
# reasoning as SaveResume's cap (see _dto.py's module docstring).


def _edit_doc(request: Request, at: str, name: str):
    """Shared guard for the editor routes: the tailored pdf filename is the
    document key; its markdown source is the sibling {stub}.md."""
    user = _actor(request, at)
    if "/" in name or ".." in name:
        raise HTTPException(400, "bad name")
    if not name.endswith(".pdf"):
        raise HTTPException(400, "bad name")
    meta = wiring.tailor_history.pdf_meta(name)
    if not meta or meta["user_id"] != user["id"]:
        raise HTTPException(404, "not found")
    md_name = Path(name).with_suffix(".md").name
    wiring.docstore.ensure_local(md_name)  # pull md source from R2 if not cached
    md_path = (OUTPUT_DIR / name).with_suffix(".md")
    return user, meta, md_path


@router.get("/edit/{name}", response_class=HTMLResponse)
def edit_page(request: Request, name: str, at: str = ""):
    user, meta, md_path = _edit_doc(request, at, name)
    if not md_path.is_file():
        # docs generated before online editing have no tracked .md source
        return templates.page(
            "Editing unavailable",
            '<div class="rise" style="max-width:620px;margin:0 auto;'
            'padding:60px 24px">'
            f'<h1>Editing unavailable</h1>'
            f'<p>This document predates online editing — its source text '
            f'is no longer available. Regenerate it from the '
            f'<a href="/">dashboard</a> to get an editable version.</p></div>')
    return editor_ui.render_editor(
        name, md_path.read_text(encoding="utf-8"),
        meta.get("kind") or "resume", meta.get("docx_filename"))


@router.put("/api/edit/{name}", response_class=PlainTextResponse)
async def save_edit(request: Request, name: str, at: str = ""):
    """Ownership + name-shape checks stay inline (matching GET /edit/{name}'s
    _edit_doc) since bad-name/not-found responses need the request path; the
    actual save + re-render (a use case, since it mutates state and isn't
    presentation) is RerenderDocument — see application/rerender_document.py.
    """
    user = _actor(request, at)
    if "/" in name or ".." in name or not name.endswith(".pdf"):
        raise HTTPException(400, "bad name")
    body = (await request.body()).decode("utf-8")
    # pandoc + weasyprint take seconds — keep them off the event loop
    result = await run_in_threadpool(
        wiring.rerender_document.execute,
        application.RerenderDocumentCommand(
            user_id=user["id"], name=name, markdown=body))
    if result.reason in ("not_found", "no_source"):
        raise HTTPException(404, result.message)
    if result.reason == "too_large":
        raise HTTPException(413, result.message)
    if not result.ok:
        raise HTTPException(502, result.message)
    return result.message
