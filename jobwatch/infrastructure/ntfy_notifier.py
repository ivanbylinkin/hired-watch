"""Send ntfy push notifications, with a 'Tailor resume' action button when applicable.

Actions are sent as the JSON array header form. The simple string form
("http, label, url, method=POST") is comma/semicolon/equals-delimited and
broke on job ids containing ':' and tokens containing delimiter characters —
JSON has no such parsing, and json.dumps' ensure_ascii keeps the header
latin-1 safe.
"""
import json
import logging
import time
import urllib.parse

import requests

from ..container import config

log = logging.getLogger("jobwatch.notify")

NTFY_URL = config.NTFY_URL
NTFY_TOKEN = config.NTFY_TOKEN        # publish token for self-hosted auth
APP_BASE = config.APP_BASE


def _post_with_retry(url: str, data: bytes, headers: dict, timeout: int = 15) -> requests.Response:
    for attempt in range(3):
        r = requests.post(url, data=data, headers=headers, timeout=timeout)
        if r.status_code == 429 and attempt < 2:
            retry_after = int(r.headers.get("Retry-After", 10))
            log.warning("ntfy 429, retry in %ds", retry_after)
            time.sleep(retry_after)
            continue
        if r.status_code >= 400:
            log.error("ntfy %d response: %s", r.status_code, r.text.strip())
        r.raise_for_status()
        return r
    r.raise_for_status()
    return r


def _headers(extra: dict) -> dict:
    h = dict(extra)
    if NTFY_TOKEN:
        h["Authorization"] = f"Bearer {NTFY_TOKEN}"
    return h


def tailor_action_url(job_id: str, action_token: str) -> str:
    return (f"{APP_BASE}/tailor/{urllib.parse.quote(job_id, safe='')}"
            f"?at={urllib.parse.quote(action_token, safe='')}")


def cover_action_url(job_id: str, action_token: str) -> str:
    return (f"{APP_BASE}/cover/{urllib.parse.quote(job_id, safe='')}"
            f"?at={urllib.parse.quote(action_token, safe='')}")


def pdf_url(filename: str, action_token: str) -> str:
    return (f"{APP_BASE}/pdf/{urllib.parse.quote(filename)}"
            f"?at={urllib.parse.quote(action_token, safe='')}")


def docx_url(filename: str, action_token: str) -> str:
    return (f"{APP_BASE}/docx/{urllib.parse.quote(filename)}"
            f"?at={urllib.parse.quote(action_token, safe='')}")


def edit_url(filename: str, action_token: str) -> str:
    return (f"{APP_BASE}/edit/{urllib.parse.quote(filename)}"
            f"?at={urllib.parse.quote(action_token, safe='')}")


def _posted_age(date_posted: str | None) -> str | None:
    if not date_posted:
        return None
    try:
        from datetime import date, datetime
        d = datetime.fromisoformat(str(date_posted)).date() \
            if "T" in str(date_posted) else date.fromisoformat(str(date_posted)[:10])
        days = (date.today() - d).days
        if days <= 0:
            return "posted today"
        if days == 1:
            return "posted 1d ago"
        return f"posted {days}d ago"
    except (ValueError, TypeError):
        return None


def send_job_alert(topic: str, job: dict, fit: int, rationale: str, effort: str,
                   tailorable: bool, action_token: str = "",
                   coverable: bool = False) -> bool:
    title = f"[{fit}%] {job['title']} @ {job['company']}"
    meta = " · ".join(x for x in [
        job["location"] or None,
        "remote" if job["remote"] else None,
        job.get("salary_text"),
        _posted_age(job.get("date_posted")),
    ] if x)
    body_parts = [rationale, f"Effort: {effort}" if effort else None, meta]
    body = "\n".join(p for p in body_parts if p)

    actions = []
    if job.get("url"):
        actions.append({"action": "view", "label": "Open posting",
                        "url": job["url"]})
    if tailorable and APP_BASE and action_token:
        actions.append({
            "action": "http", "label": "Tailor resume",
            "url": tailor_action_url(job["id"], action_token),
            "method": "POST", "clear": True,
        })
    # ntfy allows at most 3 action buttons per notification — with Open
    # posting + Tailor resume + Cover letter the cap is now full.
    if coverable and APP_BASE and action_token:
        actions.append({
            "action": "http", "label": "Cover letter",
            "url": cover_action_url(job["id"], action_token),
            "method": "POST", "clear": True,
        })

    headers = _headers({
        "Title": title.encode("utf-8", "ignore").decode("latin-1", "ignore"),
        "Priority": "high" if fit >= 90 else "default",
        "Tags": "briefcase",
    })
    if actions:
        headers["Actions"] = json.dumps(actions)

    try:
        _post_with_retry(f"{NTFY_URL}/{topic}", body.encode("utf-8"), headers)
        return True
    except Exception:
        log.exception("ntfy send failed for %s", job["id"])
        return False


def send_simple(topic: str, title: str, body: str, click_url: str | None = None,
                attach_url: str | None = None, attach_name: str | None = None,
                actions: list | None = None):
    headers = _headers({"Title": title.encode("utf-8", "ignore").decode("latin-1", "ignore")})
    if click_url:
        headers["Click"] = click_url
    if attach_url:
        headers["Attach"] = attach_url
        if attach_name:
            headers["Filename"] = attach_name
    if actions:
        headers["Actions"] = json.dumps(actions)
    try:
        _post_with_retry(f"{NTFY_URL}/{topic}", body.encode("utf-8"), headers)
        return True
    except Exception:
        log.exception("ntfy send_simple failed")
        return False


class NtfyNotifier:
    """Adapter implementing domain.gateways.Notifier by delegating to the
    module-level functions above (kept as plain functions since they carry
    no per-instance state — NTFY_URL/APP_BASE are read from config once at
    import time, same as before this class existed)."""

    def send_job_alert(self, topic: str, job: dict, fit: int, rationale: str,
                       effort: str, tailorable: bool, action_token: str = "",
                       coverable: bool = False) -> bool:
        return send_job_alert(topic, job, fit, rationale, effort, tailorable,
                              action_token, coverable)

    def send_simple(self, topic: str, title: str, body: str,
                    click_url: str | None = None, attach_url: str | None = None,
                    attach_name: str | None = None,
                    actions: list | None = None) -> bool:
        return send_simple(topic, title, body, click_url, attach_url,
                           attach_name, actions)

    def pdf_url(self, filename: str, action_token: str) -> str:
        return pdf_url(filename, action_token)

    def docx_url(self, filename: str, action_token: str) -> str:
        return docx_url(filename, action_token)

    def edit_url(self, filename: str, action_token: str) -> str:
        return edit_url(filename, action_token)

    def app_base_configured(self) -> bool:
        return bool(APP_BASE)
