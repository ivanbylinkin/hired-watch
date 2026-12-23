"""Profile/resume CRUD + LLM-assisted onboarding endpoints.

Assist endpoints rewrite rough text into structured criteria/resume, or
draft either from a plain-language interview. Synchronous — the user is
waiting on the form to review the result, unlike tailor's fire-and-forget
background task. Never auto-saves; results only ever land in the client's
JS, which the user must still Save through the existing endpoints.
"""
from fastapi import APIRouter, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field, field_validator

import logging

from ... import application
from ...container import wiring
from ..html import onboarding_content
from ._auth import require_user
from ._shared import require_feature

router = APIRouter()
log = logging.getLogger("jobwatch.app")

MAX_RESUME_CHARS = 60_000


class SearchSpec(BaseModel):
    search_term: str = Field(min_length=1, max_length=200)
    location: str = Field("", max_length=200)
    is_remote: bool = False
    results_wanted: int = Field(15, ge=1, le=100)
    hours_old: int = Field(72, ge=1, le=720)


class ProfileUpdate(BaseModel):
    notify_threshold: int = Field(ge=0, le=100)
    # length caps bound the tokens a user can push into every scoring call
    criteria: str = Field(max_length=8_000)
    effort_prompt: str = Field(max_length=2_000)
    tailor_resume: bool
    # default keeps older clients (e.g. the welcome wizard payload) valid
    cover_letter: bool = False
    score_with_resume: bool = False
    max_resume_pages: int = Field(1, ge=1, le=3)
    # free-text personal background feeding cover-letter voice; capped like
    # criteria to bound the tokens pushed into each cover-letter call. Default
    # keeps older clients (welcome wizard payload) valid.
    cover_context: str = Field("", max_length=6_000)
    # tri-state daily digest: None = auto (email iff ntfy never verified),
    # True = always, False = never. Default keeps older clients (wizard
    # payload) valid and reads as auto.
    email_digest: bool | None = None
    active: bool
    searches: list[SearchSpec] = Field(max_length=100)


@router.put("/api/profile", response_class=PlainTextResponse)
def save_profile(request: Request, payload: ProfileUpdate):
    user = require_user(request)
    entitlement = wiring.get_entitlement.execute(user["id"])
    # Configuring searches/criteria is core to Free, but the NUMBER of saved
    # searches is a tier lever (Free 1 / Basic 5 / Premium 100).
    max_searches = entitlement.limits["searches"]
    if len(payload.searches) > max_searches:
        noun = "search" if max_searches == 1 else "searches"
        return JSONResponse(
            {"error": f"your plan includes {max_searches} saved {noun} — "
             f"upgrade to track more"}, status_code=402)
    fields = {**payload.model_dump(),
              "searches": [s.model_dump() for s in payload.searches]}
    # Scoring against your resume is Basic/Premium only — pin it off for tiers
    # that don't include it rather than rejecting the whole save (also keeps
    # Free's per-eval token cost down).
    if not entitlement.limits["score_with_resume"]:
        fields["score_with_resume"] = 0
    wiring.save_profile.execute(application.SaveProfileCommand(
        user_id=user["id"], fields=fields))
    return "saved"


@router.put("/api/resume", response_class=PlainTextResponse)
async def save_resume(request: Request):
    user = require_user(request)
    # No plan gate: saving a resume is core config (Free tier scores with it).
    body = (await request.body()).decode("utf-8")
    result = wiring.save_resume.execute(application.SaveResumeCommand(
        user_id=user["id"], markdown=body))
    if not result.ok:
        raise HTTPException(413, f"resume too large ({MAX_RESUME_CHARS} chars max)")
    return "saved"


@router.post("/api/resume/upload")
async def upload_resume(request: Request, file: UploadFile):
    user = require_user(request)
    entitlement = wiring.get_entitlement.execute(user["id"])
    # Resume import is onboarding — available on every tier (no feature gate),
    # bounded only by the generous monthly anti-abuse cap.
    data = await file.read()
    result = wiring.import_resume.execute(application.ImportResumeCommand(
        user_id=user["id"], filename=file.filename or "", data=data,
        limit=entitlement.limits["upload"]))
    if result.reason == "quota":
        raise HTTPException(429, "monthly resume-import limit reached — resets on the 1st")
    if result.reason == "bad_file":
        raise HTTPException(422, result.error)
    log.info("resume import for %s: %d bytes -> %d chars markdown",
             user["email"], len(data), len(result.markdown))
    return {"markdown": result.markdown, "note": result.note}


# ============================================================= assist API

def _clean_answers(answers: dict[str, str], allowed: list[dict],
                   max_len: int) -> dict[str, str]:
    """Drop unknown keys and cap each value — the LLM only ever sees vetted
    question ids and bounded text, closing off a field-injection path."""
    allowed_ids = {q["id"] for q in allowed}
    return {k: v[:max_len] for k, v in answers.items()
            if k in allowed_ids and isinstance(v, str) and v.strip()}


class ImproveRequest(BaseModel):
    criteria: str = Field(min_length=20, max_length=8_000)


class InterviewRequest(BaseModel):
    answers: dict[str, str]

    @field_validator("answers")
    @classmethod
    def _clean(cls, v):
        cleaned = _clean_answers(v, onboarding_content.INTERVIEW_QUESTIONS, 1_000)
        if len(cleaned) < 2:
            raise ValueError("answer at least two questions")
        return cleaned


class ResumeImproveRequest(BaseModel):
    markdown: str = Field(min_length=100, max_length=MAX_RESUME_CHARS)


class ResumeInterviewRequest(BaseModel):
    answers: dict[str, str]

    @field_validator("answers")
    @classmethod
    def _clean(cls, v):
        cleaned = _clean_answers(
            v, onboarding_content.RESUME_INTERVIEW_QUESTIONS, 4_000)
        if len(cleaned) < 2:
            raise ValueError("answer at least two questions")
        return cleaned


class SearchInterviewRequest(BaseModel):
    answers: dict[str, str]

    @field_validator("answers")
    @classmethod
    def _clean(cls, v):
        cleaned = _clean_answers(
            v, onboarding_content.SEARCH_INTERVIEW_QUESTIONS, 1_000)
        if len(cleaned) < 1:
            raise ValueError("answer at least one question")
        return cleaned


@router.post("/api/criteria/improve")
def improve_criteria(request: Request, payload: ImproveRequest):
    user = require_user(request)
    entitlement = wiring.get_entitlement.execute(user["id"])
    gate = require_feature(entitlement, "improve")   # Premium-only
    if gate:
        return gate
    result = wiring.improve_criteria.execute(application.ImproveCriteriaCommand(
        user_id=user["id"], criteria=payload.criteria,
        limit=entitlement.limits["improve"]))
    if result.reason == "quota":
        raise HTTPException(429, "monthly Improve-With-AI limit reached — resets on the 1st")
    if result.reason == "llm_error":
        raise HTTPException(502, f"the model didn't cooperate — try again ({result.error})")
    return {"criteria": result.criteria}


@router.post("/api/criteria/interview")
def interview_criteria(request: Request, payload: InterviewRequest):
    user = require_user(request)
    entitlement = wiring.get_entitlement.execute(user["id"])
    # Onboarding — all tiers, no feature gate; monthly anti-abuse cap only.
    result = wiring.interview_criteria.execute(application.InterviewCriteriaCommand(
        user_id=user["id"], answers=payload.answers,
        limit=entitlement.limits["onboard"]))
    if result.reason == "quota":
        raise HTTPException(429, "monthly setup-assist limit reached — resets on the 1st")
    if result.reason == "llm_error":
        raise HTTPException(502, f"the model didn't cooperate — try again ({result.error})")
    return {"criteria": result.criteria, "effort_prompt": result.effort_prompt}


@router.post("/api/resume/improve")
def improve_resume(request: Request, payload: ResumeImproveRequest):
    user = require_user(request)
    entitlement = wiring.get_entitlement.execute(user["id"])
    gate = require_feature(entitlement, "improve")   # Premium-only
    if gate:
        return gate
    result = wiring.improve_resume.execute(application.ImproveResumeCommand(
        user_id=user["id"], markdown=payload.markdown,
        limit=entitlement.limits["improve"]))
    if result.reason == "quota":
        raise HTTPException(429, "monthly Improve-With-AI limit reached — resets on the 1st")
    if result.reason == "llm_error":
        raise HTTPException(502, f"the model didn't cooperate — try again ({result.error})")
    return {"markdown": result.markdown}


@router.get("/api/locations")
def search_locations(request: Request, q: str = ""):
    # Only requires a logged-in user (not an active subscription) — it powers
    # the onboarding location field, which users reach before subscribing.
    require_user(request)
    q = q.strip()
    if len(q) < 2:
        return {"locations": []}
    return {"locations": wiring.search_locations.execute(q[:100])}


@router.post("/api/searches/interview")
def interview_searches(request: Request, payload: SearchInterviewRequest):
    user = require_user(request)
    entitlement = wiring.get_entitlement.execute(user["id"])
    # Onboarding (LLM-assisted search setup) — all tiers, no feature gate;
    # monthly anti-abuse cap only, like the other interview→draft paths.
    result = wiring.interview_searches.execute(application.InterviewSearchesCommand(
        user_id=user["id"], answers=payload.answers,
        limit=entitlement.limits["onboard"]))
    if result.reason == "quota":
        raise HTTPException(429, "monthly setup-assist limit reached — resets on the 1st")
    if result.reason == "llm_error":
        raise HTTPException(502, f"the model didn't cooperate — try again ({result.error})")
    return {"searches": result.searches}


@router.post("/api/resume/interview")
def interview_resume(request: Request, payload: ResumeInterviewRequest):
    user = require_user(request)
    entitlement = wiring.get_entitlement.execute(user["id"])
    # Onboarding — all tiers, no feature gate; monthly anti-abuse cap only.
    result = wiring.interview_resume.execute(application.InterviewResumeCommand(
        user_id=user["id"], answers=payload.answers,
        limit=entitlement.limits["onboard"]))
    if result.reason == "quota":
        raise HTTPException(429, "monthly setup-assist limit reached — resets on the 1st")
    if result.reason == "llm_error":
        raise HTTPException(502, f"the model didn't cooperate — try again ({result.error})")
    return {"markdown": result.markdown}
