"""'Evaluate a job you found': GET /found (form) + POST /found (fetch/paste →
score synchronously → optionally schedule tailor/cover).

Scoring runs inline (fast enough — one LLM call) so the result page can show
the fit immediately; tailoring/cover-letter generation is slow, so those reuse
tailor_routes' background-task wrappers exactly like /tailor and /cover do.
The evaluated job is persisted by the use case, so it also appears on the
normal dashboard afterward.
"""
import logging

from fastapi import APIRouter, BackgroundTasks, Form, Request
from fastapi.responses import HTMLResponse

from ...container import wiring
from ...domain.errors import CreditExhausted, RateLimited
from ..html import found_ui
from ._shared import _actor
from .tailor_routes import _run_cover, _run_tailor

router = APIRouter()
log = logging.getLogger("jobwatch.presentation.found_routes")


def _flags(prof, resume_md: str) -> tuple[bool, bool]:
    """(tailorable, coverable) — the setting toggle AND a saved resume, same
    preconditions the /tailor and /cover endpoints enforce."""
    has_resume = bool((resume_md or "").strip())
    return (bool(prof and prof.tailor_resume) and has_resume,
            bool(prof and prof.cover_letter) and has_resume)


@router.get("/found", response_class=HTMLResponse)
def found_form(request: Request):
    user = _actor(request, "")
    prof = wiring.profiles.get_profile(user["id"])
    resume_md = wiring.profiles.get_resume_md(user["id"])
    tailorable, coverable = _flags(prof, resume_md)
    return HTMLResponse(found_ui.render_found_form(
        user, tailorable=tailorable, coverable=coverable))


@router.post("/found", response_class=HTMLResponse)
def found_submit(request: Request, background: BackgroundTasks,
                 url: str = Form(""), description: str = Form(""),
                 title: str = Form(""), company: str = Form(""),
                 location: str = Form(""), do_tailor: int = Form(0),
                 do_cover: int = Form(0)):
    user = _actor(request, "")
    entitlement = wiring.get_entitlement.execute(user["id"])
    # No plan gate: evaluating a found job is a core evaluation, available on
    # every tier and throttled by the same monthly/daily caps as the poller.

    prof = wiring.profiles.get_profile(user["id"])
    resume_md = wiring.profiles.get_resume_md(user["id"])
    tailorable, coverable = _flags(prof, resume_md)

    url, description = url.strip(), description.strip()
    if not url and not description:
        return HTMLResponse(found_ui.render_found_form(
            user, tailorable=tailorable, coverable=coverable,
            error="Paste a job URL to get started."))

    # Same cap ladder as the poller: the per-tier MONTHLY evaluation cap
    # first, then the daily safety cap.
    if not wiring.usage.bump_usage_monthly(
            user["id"], "score", entitlement.limits["score_month"]):
        return HTMLResponse(found_ui.render_found_form(
            user, url=url, description=description, tailorable=tailorable,
            coverable=coverable,
            error="Monthly evaluation limit reached — resets on the 1st."))
    if not wiring.usage.bump_usage(
            user["id"], "score", entitlement.limits["score"]):
        return HTMLResponse(found_ui.render_found_form(
            user, url=url, description=description, tailorable=tailorable,
            coverable=coverable,
            error="Daily evaluation limit reached — try again tomorrow."))

    # Same two failure modes poll_user.py handles for the background poller
    # (application/poll_user.py) — scoring here runs synchronously, so an
    # unhandled raise would 500 the request instead of leaving the job
    # unscored. The posting is already persisted by evaluate_found_job before
    # scoring runs, so it still lands on the dashboard either way.
    try:
        result = wiring.evaluate_found_job.execute(
            user["id"], url=url, pasted_text=description, title=title,
            company=company, location=location)
    except RateLimited:
        return HTMLResponse(found_ui.render_found_form(
            user, url=url, description=description, tailorable=tailorable,
            coverable=coverable,
            error="Scoring is rate-limited right now — try again in a "
                  "minute."))
    except CreditExhausted:
        return HTMLResponse(found_ui.render_found_form(
            user, url=url, description=description, tailorable=tailorable,
            coverable=coverable,
            error="Monthly LLM budget reached — scoring resumes on the 1st."))

    if result.needs_paste:
        src = result.site.title() if result.site else "that link"
        return HTMLResponse(found_ui.render_found_form(
            user, url=url, description=description, tailorable=tailorable,
            coverable=coverable, needs_paste=True,
            error=f"Couldn't fetch the posting from {src} automatically — "
                  f"paste the job description below and we'll evaluate it."))

    job = result.job
    # Optionally kick off tailor/cover in the background (same pre-flight +
    # quota + status bookkeeping as the /tailor and /cover endpoints).
    # Tailored resumes and cover letters share one monthly counter ("tailor");
    # cover additionally requires the tier capability flag limits["cover"].
    tailoring = covering = False
    if do_tailor and tailorable and job.tailor_status != "requested":
        if wiring.usage.bump_usage_monthly(user["id"], "tailor", entitlement.limits["tailor"]):
            wiring.jobs.set_tailor_status(user["id"], job.id, "requested")
            background.add_task(_run_tailor, user["id"], job, resume_md,
                                user["ntfy_topic"], user["action_token"])
            tailoring = True
    if (do_cover and coverable and entitlement.limits["cover"]
            and job.cover_status != "requested"):
        if wiring.usage.bump_usage_monthly(user["id"], "tailor", entitlement.limits["tailor"]):
            wiring.jobs.set_cover_status(user["id"], job.id, "requested")
            background.add_task(_run_cover, user["id"], job, resume_md,
                                user["ntfy_topic"], user["action_token"],
                                prof.cover_context)
            covering = True

    return HTMLResponse(found_ui.render_found_result(
        user, result, tailoring=tailoring, covering=covering))
