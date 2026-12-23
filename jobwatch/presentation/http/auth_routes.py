"""Login/signup/logout, email confirmation, and forgot/reset-password
pages + form handlers. Session-cookie issuance goes through
_shared._set_session_cookie so account_routes' change_password reuses the
exact same cookie semantics.
"""
from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from ... import application
from ...container import config, wiring
from ..html import auth_ui
from ._auth import SESSION_COOKIE, rate_limited, session_user
from ._shared import (_set_session_cookie, instant_access_open,
                      signup_is_invite_only, rate_capped, turnstile_ok,
                      waitlist_wave)

router = APIRouter()


def _safe_next(nxt: str) -> str:
    # relative paths only — no open redirect
    return nxt if nxt.startswith("/") and not nxt.startswith("//") else "/"


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request, next: str = ""):
    if session_user(request):
        return RedirectResponse("/", status_code=303)
    return HTMLResponse(auth_ui.login_page(next_url=_safe_next(next) if next else ""))


@router.post("/login", response_class=HTMLResponse)
def login_submit(request: Request, email: str = Form(""),
                 password: str = Form(""), next: str = Form("")):
    if rate_limited(request, "login"):
        return HTMLResponse(auth_ui.login_page(
            "Too many attempts — wait a minute.", email=email), status_code=429)
    result = wiring.log_in.execute(
        application.LogInCommand(email=email, password=password))
    if not result.ok:
        if result.reason == "unconfirmed":
            return HTMLResponse(auth_ui.check_email_page(result.email))
        return HTMLResponse(auth_ui.login_page(
            "Wrong email or password.", email=result.email), status_code=401)
    resp = RedirectResponse(_safe_next(next), status_code=303)
    _set_session_cookie(resp, result.session_token)
    return resp


@router.post("/logout")
def logout(request: Request):
    wiring.log_out.execute(application.LogOutCommand(
        raw_token=request.cookies.get(SESSION_COOKIE, "")))
    resp = RedirectResponse("/login", status_code=303)
    resp.delete_cookie(SESSION_COOKIE)
    return resp


@router.get("/signup", response_class=HTMLResponse)
def signup_page(invite_token: str = "", intent: str = ""):
    # No invite token in an invite-only mode (waitlist mode, or beta cap
    # reached): capture the address instead of showing a form that can only
    # fail. With ?invite_token=... the signup form renders as usual, carrying
    # the token through a hidden field. Admin-set Instant Access Mode also
    # opens the real form with no token needed, while slots remain — SignUp
    # itself re-checks and consumes the slot on submit.
    if signup_is_invite_only() and not invite_token and not instant_access_open():
        return HTMLResponse(auth_ui.waitlist_page(wave=waitlist_wave()))
    resp = HTMLResponse(auth_ui.signup_page(
        invite_token=invite_token, signup_mode=config.SIGNUP_MODE,
        turnstile_site_key=config.TURNSTILE_SITE_KEY))
    # "Start 7-day Premium trial" CTAs link here with ?intent=trial. Stash it in
    # a short-lived cookie so the post-confirm /welcome page can surface the
    # trial CTA (best-effort, same browser). Non-'trial' values are ignored.
    if intent == "trial":
        resp.set_cookie("jw_intent", "trial", max_age=3600, httponly=True,
                        samesite="lax", secure=config.COOKIE_SECURE)
    return resp


@router.post("/signup", response_class=HTMLResponse)
def signup_submit(request: Request, display_name: str = Form(""),
                  email: str = Form(""), password: str = Form(""),
                  invite: str = Form(""), invite_token: str = Form(""),
                  tos_accepted: bool = Form(False),
                  cf_turnstile_response: str = Form("", alias="cf-turnstile-response")):
    if rate_limited(request, "signup"):
        return HTMLResponse(auth_ui.signup_page(
            "Too many attempts — wait a minute.", email=email,
            display_name=display_name, invite_token=invite_token,
            signup_mode=config.SIGNUP_MODE,
            turnstile_site_key=config.TURNSTILE_SITE_KEY),
            status_code=429)
    # Durable per-IP daily cap — public signup only (see config.SIGNUP_MODE
    # docstring); the in-memory rate_limited above is burst protection, this
    # is the backstop that survives a restart / holds across workers.
    if config.SIGNUP_MODE == "open":
        client_ip = request.client.host if request.client else "?"
        if rate_capped("signup_ip", client_ip, config.SIGNUPS_PER_IP_PER_DAY):
            return HTMLResponse(auth_ui.signup_page(
                "Too many signups from this network today — try again "
                "tomorrow.", email=email, display_name=display_name,
                invite_token=invite_token, signup_mode=config.SIGNUP_MODE,
                turnstile_site_key=config.TURNSTILE_SITE_KEY),
                status_code=429)
    if not turnstile_ok(request, cf_turnstile_response):
        return HTMLResponse(auth_ui.signup_page(
            "Verification failed — please try again.", email=email,
            display_name=display_name, invite_token=invite_token,
            signup_mode=config.SIGNUP_MODE,
            turnstile_site_key=config.TURNSTILE_SITE_KEY),
            status_code=400)
    result = wiring.sign_up.execute(application.SignUpCommand(
        invite=invite, email=email, password=password,
        display_name=display_name, invite_token=invite_token,
        tos_accepted=tos_accepted))
    if not result.ok:
        if result.reason == "beta_full":
            # cap reached and no valid invite token — offer the waitlist
            return HTMLResponse(auth_ui.waitlist_page(
                result.error, email=result.email, wave=waitlist_wave()),
                status_code=403)
        return HTMLResponse(auth_ui.signup_page(
            result.error, email=result.email, display_name=result.display_name,
            invite_token=invite_token, signup_mode=config.SIGNUP_MODE,
            turnstile_site_key=config.TURNSTILE_SITE_KEY), status_code=400)
    if result.session_token:
        # Instant Access Mode: signed straight in on an unconfirmed account —
        # skip the "check your email" page, land on the dashboard, which
        # shows the unverified-email banner (dashboard_routes._dashboard_banner).
        resp = RedirectResponse("/", status_code=303)
        _set_session_cookie(resp, result.session_token)
        return resp
    return HTMLResponse(auth_ui.check_email_page(
        result.email, turnstile_site_key=config.TURNSTILE_SITE_KEY))


@router.post("/waitlist", response_class=HTMLResponse)
def waitlist_submit(request: Request, email: str = Form("")):
    if rate_limited(request, "waitlist"):
        return HTMLResponse(auth_ui.waitlist_page(
            "Too many attempts — wait a minute.", email=email,
            wave=waitlist_wave()), status_code=429)
    result = wiring.join_waitlist.execute(
        application.JoinWaitlistCommand(email=email))
    if not result.ok:
        return HTMLResponse(auth_ui.waitlist_page(
            result.error, email=result.email, wave=waitlist_wave()),
            status_code=400)
    # same page whether the address was new or already listed — no leak
    return HTMLResponse(auth_ui.waitlist_joined_page(result.email, waitlist_wave()))


@router.post("/resend-confirmation", response_class=HTMLResponse)
def resend_confirmation(request: Request, email: str = Form(""),
                        cf_turnstile_response: str = Form("", alias="cf-turnstile-response")):
    if rate_limited(request, "resend"):
        raise HTTPException(429, "too many requests")
    norm_email = email.strip().lower()
    # Durable per-address daily cap (both signup modes — Resend cost/
    # reputation) plus Turnstile when configured. No-leak: on either check
    # failing, silently skip the resend and render the identical page —
    # matches this route's existing no-account-enumeration style.
    if turnstile_ok(request, cf_turnstile_response) and not rate_capped(
            "email_addr", norm_email, config.EMAILS_PER_ADDRESS_PER_DAY):
        result = wiring.resend_confirmation.execute(
            application.ResendConfirmationCommand(email=email))
        norm_email = result.email
    return HTMLResponse(auth_ui.check_email_page(
        norm_email, turnstile_site_key=config.TURNSTILE_SITE_KEY))


@router.get("/confirm", response_class=HTMLResponse)
def confirm_email(token: str = ""):
    result = wiring.confirm_email.execute(application.ConfirmEmailCommand(token=token))
    if not result.ok:
        return HTMLResponse(auth_ui.confirm_result_page(False), status_code=400)
    resp = HTMLResponse(auth_ui.confirm_result_page(True))
    _set_session_cookie(resp, result.session_token)
    return resp


@router.get("/forgot", response_class=HTMLResponse)
def forgot_page():
    return HTMLResponse(auth_ui.forgot_page(
        turnstile_site_key=config.TURNSTILE_SITE_KEY))


@router.post("/forgot", response_class=HTMLResponse)
def forgot_submit(request: Request, email: str = Form(""),
                  cf_turnstile_response: str = Form("", alias="cf-turnstile-response")):
    if rate_limited(request, "forgot"):
        return HTMLResponse(auth_ui.forgot_page(
            "Too many attempts — wait a minute.", "error",
            turnstile_site_key=config.TURNSTILE_SITE_KEY), status_code=429)
    norm_email = email.strip().lower()
    # Durable per-address daily cap (both signup modes) plus Turnstile when
    # configured; same no-leak response either way as the checks below.
    if turnstile_ok(request, cf_turnstile_response) and not rate_capped(
            "email_addr", norm_email, config.EMAILS_PER_ADDRESS_PER_DAY):
        wiring.request_password_reset.execute(
            application.RequestPasswordResetCommand(email=email))
    # same response either way — no account enumeration
    return HTMLResponse(auth_ui.forgot_page(
        "If that address has an account, a reset link is on its way.", "ok",
        turnstile_site_key=config.TURNSTILE_SITE_KEY))


@router.get("/reset", response_class=HTMLResponse)
def reset_page(token: str = ""):
    if not token:
        return RedirectResponse("/forgot", status_code=303)
    return HTMLResponse(auth_ui.reset_page(token))


@router.post("/reset", response_class=HTMLResponse)
def reset_submit(request: Request, token: str = Form(""),
                 password: str = Form("")):
    if rate_limited(request, "reset"):
        raise HTTPException(429, "too many requests")
    result = wiring.reset_password.execute(
        application.ResetPasswordCommand(token=token, password=password))
    if not result.ok:
        if result.reason == "short_password":
            return HTMLResponse(auth_ui.reset_page(
                token, "Password must be at least 10 characters."), status_code=400)
        return HTMLResponse(auth_ui.reset_page(
            "", "That reset link is invalid or expired — request a new one."),
            status_code=400)
    return HTMLResponse(auth_ui.reset_done_page())
