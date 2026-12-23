"""Unauthenticated, crawler-facing endpoints: health check, robots.txt,
sitemap.xml, and the legal pages (Terms of Service, Privacy Policy). The
landing-vs-dashboard branch of GET / lives in dashboard_routes.py — see
that module's docstring for why it isn't split into a separate handler
here.

Also POST /api/feedback: the site-wide feedback widget's submit endpoint
(presentation/html/templates.py's page() injects the widget on every page).
Reachable logged in or logged out — abuse defense mirrors signup's (burst
limiter + durable per-IP daily cap), see _auth.rate_limited/_shared.rate_capped.
"""
import logging

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse
from pydantic import BaseModel

from ...container import config, sunset, wiring
from ..html import legal_ui
from ..html.templates import _FAVICON
from ._auth import rate_limited, session_user
from ._shared import rate_capped

log = logging.getLogger("jobwatch.health")

router = APIRouter()

# Static content-revision date for <lastmod> in the sitemap (bump when the
# public pages change materially). The inline SVG favicon doubles as the PWA
# manifest icon so no static image file is required.
_SITEMAP_LASTMOD = "2026-07-22"
_MANIFEST_ICON = _FAVICON


@router.get("/livez")
def livez():
    """Liveness probe (public, unauthenticated). Process-up only — NO db,
    NO locks, NO downstream calls. This is what the container HEALTHCHECK
    (Dockerfile / compose) gates routing on: it must stay green whenever the
    web process can accept a connection, so that a busy worker or a cold/
    contended Postgres does NOT evict the container from Traefik's backend
    pool and 504 the whole app. Use /health (below) for db readiness."""
    return JSONResponse({"status": "ok"})


@router.get("/health")
def health():
    """Readiness / db-writability probe (public, unauthenticated). One
    SELECT plus one KV upsert (poll_state key 'health_probe'). Any db failure
    (locked file, disk full, corrupt db, missing volume) → 503 "degraded".

    This is a MONITORING endpoint for uptime checkers/alerting — do NOT point
    the container HEALTHCHECK at it. Gating container routing on a db-write
    probe means load or a cold db marks the container unhealthy and drops it
    from Traefik, causing app-wide 504s; use /livez for that."""
    try:
        wiring.health_check.execute()
    except Exception:
        log.exception("health probe failed")
        return JSONResponse({"status": "degraded"}, status_code=503)
    return JSONResponse({"status": "ok"})


@router.get("/terms", response_class=HTMLResponse)
def terms():
    return HTMLResponse(legal_ui.render_terms())


@router.get("/privacy", response_class=HTMLResponse)
def privacy():
    return HTMLResponse(legal_ui.render_privacy())


class FeedbackSubmission(BaseModel):
    message: str
    email: str = ""
    page_path: str = ""


@router.post("/api/feedback")
def submit_feedback(request: Request, payload: FeedbackSubmission):
    if rate_limited(request, "feedback"):
        raise HTTPException(429, "too many attempts — wait a minute")
    client_ip = request.client.host if request.client else "?"
    if rate_capped("feedback_ip", client_ip, config.FEEDBACK_PER_IP_PER_DAY):
        raise HTTPException(429, "daily feedback limit reached — try again tomorrow")
    user = session_user(request)
    result = wiring.submit_feedback.execute(
        payload.message, user_id=(user["id"] if user else None),
        email=payload.email, page_path=payload.page_path)
    if not result.ok:
        raise HTTPException(400, result.error or "message is required")
    return {"ok": True}


# ============================================================ crawlers

def _public_base(request: Request) -> str:
    return config.APP_BASE_URL or str(request.base_url).rstrip("/")


@router.get("/robots.txt", response_class=PlainTextResponse)
def robots_txt(request: Request):
    # index only the public pages; everything stateful stays out of Google.
    # /admin is already noindex + unlinked; disallow it here as defense-in-depth.
    disallow = ["/settings", "/welcome", "/api/", "/confirm", "/reset",
                "/forgot", "/logout", "/resend-confirmation", "/status",
                "/poll", "/tailor/", "/cover/", "/pdf/", "/docx/", "/edit/",
                "/admin", "/health", "/livez", "/static/"]
    lines = ["User-agent: *"] + [f"Disallow: {p}" for p in disallow]
    lines.append(f"Sitemap: {_public_base(request)}/sitemap.xml")
    return "\n".join(lines) + "\n"


@router.get("/sitemap.xml")
def sitemap_xml(request: Request):
    base = _public_base(request)
    # the indexable public surface: landing, auth entry points, legal pages.
    # (path, changefreq, priority) — landing is the ranking target.
    pages = (
        ("/", "weekly", "1.0"),
        ("/pricing", "weekly", "0.8"),
        ("/login", "monthly", "0.5"),
        ("/signup", "monthly", "0.5"),
        ("/terms", "yearly", "0.3"),
        ("/privacy", "yearly", "0.3"),
    )
    urls = "".join(
        f"<url><loc>{base}{p}</loc><lastmod>{_SITEMAP_LASTMOD}</lastmod>"
        f"<changefreq>{cf}</changefreq><priority>{pr}</priority></url>"
        for p, cf, pr in pages if not sunset.blocks("GET", p))
    xml = ('<?xml version="1.0" encoding="UTF-8"?>'
           '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
           f"{urls}</urlset>")
    return PlainTextResponse(xml, media_type="application/xml")


@router.get("/manifest.webmanifest")
def manifest():
    """Minimal PWA manifest (referenced from every page head in templates.py)
    so mobile "add to home screen" and crawlers get a name/theme/icon. The
    icon reuses the inline SVG favicon data URI — no static file needed."""
    return JSONResponse({
        "name": "Hired Watch",
        "short_name": "Hired Watch",
        "description": "AI job-search agent: watches LinkedIn & Indeed, scores "
                       "every posting, and pushes tailored matches to your phone.",
        "start_url": "/",
        "display": "standalone",
        "background_color": "#161310",
        "theme_color": "#161310",
        "icons": [{"src": _MANIFEST_ICON, "sizes": "any", "type": "image/svg+xml"}],
    }, media_type="application/manifest+json")
