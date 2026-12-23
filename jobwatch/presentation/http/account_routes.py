"""ntfy topic/test-notify, action-token regeneration, password change, and
account deletion/export. change_password reuses _shared._set_session_cookie
so a password change re-issues a fresh session the same way login does.

Deletion and export are both password-gated/rate-limited: deletion because
it's irreversible, export because it's a way to dump another user's data if
the session-auth check ever slipped (it can't here — require_user always
scopes to the caller's own account — but a durable ceiling costs nothing).
Export's cap is enforced inside ExportAccount itself (usage.bump_usage,
kind="export") since it's a per-day *count* limit, not a burst limit;
deletion uses the in-memory per-IP burst limiter (_auth.rate_limited) like
every other auth-adjacent POST in this app, since a wrong-password guess
should be throttled per attempt, not per day.
"""
import io
import json
import logging
import zipfile
from dataclasses import asdict

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, PlainTextResponse, StreamingResponse
from pydantic import BaseModel, Field

from ... import application
from ...container import config, wiring
from ._auth import SESSION_COOKIE, rate_limited, require_user
from ._shared import _set_session_cookie

router = APIRouter()
log = logging.getLogger("jobwatch.app")


@router.get("/api/usage")
def get_usage(request: Request):
    """Today's quota usage vs the caller's own entitlement limits, plus
    month-to-date OpenRouter spend (None when the credit-cap feature is off
    or the user has no per-user key yet) — backs the Settings page's Usage
    panel (presentation/html/settings_ui.py) and is fetchable standalone."""
    user = require_user(request)
    result = wiring.get_usage_summary.execute(user["id"])
    return asdict(result)


@router.post("/api/account/resend-confirmation", response_class=PlainTextResponse)
def account_resend_confirmation(request: Request):
    """Resend the confirm-email link to the caller's own address. Used by the
    dashboard's unverified-email banner (billing_ui.unverified_banner) —
    separate from the public POST /resend-confirmation because that route
    requires a Turnstile token when configured, which an already-authenticated
    dashboard button doesn't render; require_user is the abuse defense here
    instead."""
    user = require_user(request)
    if rate_limited(request, "resend"):
        raise HTTPException(429, "too many requests")
    wiring.resend_confirmation.execute(
        application.ResendConfirmationCommand(email=user["email"]))
    return "sent"


@router.post("/api/ntfy/test", response_class=PlainTextResponse)
def ntfy_test(request: Request):
    user = require_user(request)
    ok = wiring.send_test_notification.execute(user["id"])
    if not ok:
        raise HTTPException(502, "ntfy publish failed — check server logs")
    return "sent"


@router.post("/api/ntfy/regenerate-topic")
def regenerate_topic(request: Request):
    user = require_user(request)
    topic = wiring.regenerate_topic.execute(user["id"])
    log.info("ntfy topic regenerated for %s", user["email"])
    return {"topic": topic}


@router.post("/api/action-token/regenerate", response_class=PlainTextResponse)
def regenerate_action_token(request: Request):
    user = require_user(request)
    wiring.regenerate_action_token.execute(user["id"])
    log.info("action token regenerated for %s", user["email"])
    return "regenerated"


class PasswordChange(BaseModel):
    current: str
    new: str = Field(min_length=10)


@router.post("/api/account/password", response_class=PlainTextResponse)
def change_password(request: Request, payload: PasswordChange):
    user = require_user(request)
    result = wiring.change_password.execute(application.ChangePasswordCommand(
        user_id=user["id"], current_password=payload.current,
        new_password=payload.new))
    if not result.ok:
        raise HTTPException(400, "current password is wrong")
    resp = PlainTextResponse("updated")
    _set_session_cookie(resp, result.session_token)
    return resp


class DeleteAccountRequest(BaseModel):
    password: str


@router.post("/api/account/delete")
def delete_account(request: Request, payload: DeleteAccountRequest):
    user = require_user(request)
    if rate_limited(request, "delete"):
        raise HTTPException(429, "too many attempts — wait a minute")
    result = wiring.delete_account.execute(application.DeleteAccountCommand(
        user_id=user["id"], password=payload.password))
    if not result.ok:
        raise HTTPException(403, "wrong password")
    log.info("account deleted: %s", user["email"])
    resp = JSONResponse({"deleted": True})
    resp.delete_cookie(SESSION_COOKIE)
    return resp


@router.get("/api/account/export")
def export_account(request: Request):
    user = require_user(request)
    result = wiring.export_account.execute(
        application.ExportAccountCommand(user_id=user["id"]))
    if not result.ok:
        raise HTTPException(429, "daily export limit reached — try again tomorrow")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("data.json", json.dumps(result.data, indent=2, default=str))
        for filename in result.filenames or []:
            if not wiring.docstore.ensure_local(filename):  # pull from R2
                continue
            path = config.TAILOR_OUTPUT_DIR / filename
            if path.is_file():
                zf.write(path, arcname=filename)
    buf.seek(0)
    return StreamingResponse(
        buf, media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="hired-watch-export.zip"'})
