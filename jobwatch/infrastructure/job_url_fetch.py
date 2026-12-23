"""Fetch a single job posting the user found themselves, by URL.

The normal pipeline is search-only (domain.gateways.JobSource.search) — there
is no fetch-one-by-URL path. This module adds one for the "evaluate a job I
found" feature (application/evaluate_found_job.py): parse the job id out of a
LinkedIn/Indeed URL and pull that exact posting.

Reality: LinkedIn exposes a public guest endpoint for a single posting (the
same one JobSpy uses to enrich descriptions), so that resolves. Indeed and
Adzuna have no reliable fetch-one-by-id path from a datacenter IP (anti-bot /
API is search-only), so those return None and the route falls back to letting
the user paste the description — exactly the flow the product decision calls
for.

Returned dicts match the normalized posting shape jobwatch/infrastructure/
jobspy_source.py produces, so JobRepo.insert_job and the scoring/tailor/cover
stack consume them unchanged.
"""
import hashlib
import logging
import re

import requests
from bs4 import BeautifulSoup

log = logging.getLogger("jobwatch.job_url_fetch")

_LINKEDIN_GUEST = "https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{}"
_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/124.0 Safari/537.36",
    "Accept-Language": "en-US,en;q=0.9",
}
_DESC_CAP = 12000  # same scoring-token cap jobspy_source applies


def _job_id(site: str, key: str) -> str:
    """Match jobspy_source._job_id's "{site}:{sha1[:16]}" scheme so a manually
    fetched posting dedupes against the same posting if the poller later
    scrapes it."""
    return f"{site}:{hashlib.sha1(str(key).encode()).hexdigest()[:16]}"


def parse_job_url(url: str) -> tuple[str, str] | None:
    """(site, site_job_id) for a recognized posting URL, else None.

    site ∈ {"linkedin", "indeed", "adzuna"}. Only LinkedIn's id is actually
    fetchable today (see fetch_by_url); the others are recognized so the route
    can name the source in its "couldn't fetch — paste it" message.
    """
    u = (url or "").strip()
    if not u:
        return None
    # LinkedIn: /jobs/view/{id}, or ?currentJobId={id}
    m = (re.search(r"/jobs/view/(\d+)", u)
         or re.search(r"[?&]currentJobId=(\d+)", u))
    if m and "linkedin." in u:
        return "linkedin", m.group(1)
    # Indeed: ?jk={key} (viewjob or search result)
    m = re.search(r"[?&]jk=([0-9a-f]+)", u)
    if m and "indeed." in u:
        return "indeed", m.group(1)
    # Adzuna: /land/ad/{id} or /details/{id}
    m = re.search(r"/(?:land/ad|details)/(\d+)", u)
    if m and "adzuna." in u:
        return "adzuna", m.group(1)
    return None


def _fetch_linkedin(job_id: str, url: str) -> dict | None:
    try:
        resp = requests.get(_LINKEDIN_GUEST.format(job_id), headers=_HEADERS,
                            timeout=15)
    except requests.RequestException:
        log.warning("linkedin guest fetch failed for %s", job_id, exc_info=True)
        return None
    if resp.status_code != 200 or not resp.text.strip():
        log.info("linkedin guest fetch %s -> HTTP %s", job_id, resp.status_code)
        return None
    soup = BeautifulSoup(resp.text, "html.parser")

    def _txt(selector: str) -> str:
        el = soup.select_one(selector)
        return el.get_text(" ", strip=True) if el else ""

    title = _txt(".top-card-layout__title") or _txt("h1")
    company = _txt(".topcard__org-name-link") or _txt(".topcard__flavor")
    location = _txt(".topcard__flavor--bullet")
    desc_el = soup.select_one(".show-more-less-html__markup") \
        or soup.select_one(".description__text")
    description = desc_el.get_text("\n", strip=True) if desc_el else ""
    if not title and not description:
        # page rendered but wasn't a real posting (login wall / expired)
        return None
    return {
        "id": _job_id("linkedin", url),
        "site": "linkedin",
        "title": title or "Untitled",
        "company": company or "Unknown",
        "location": location or "",
        "remote": 1 if re.search(r"\bremote\b", location, re.I) else 0,
        "url": url,
        "salary_text": None,
        "date_posted": None,
        "description": description[:_DESC_CAP],
    }


def fetch_by_url(url: str) -> dict | None:
    """Best-effort fetch of the exact posting at `url`. Returns a normalized
    posting dict, or None if the URL is unrecognized or the posting can't be
    resolved (the caller then asks the user to paste the description)."""
    parsed = parse_job_url(url)
    if not parsed:
        return None
    site, site_job_id = parsed
    if site == "linkedin":
        return _fetch_linkedin(site_job_id, url)
    # Indeed / Adzuna: no reliable fetch-one-by-id path — paste fallback.
    log.info("no fetch-by-url support for %s; deferring to paste fallback", site)
    return None


def job_from_pasted(text: str, url: str = "", title: str = "",
                    company: str = "", location: str = "") -> dict:
    """Build a posting dict from a user-pasted description when fetch_by_url
    couldn't resolve the posting. The id is hashed off the URL (if any) or the
    text so re-submitting the same paste dedupes to one job row."""
    parsed = parse_job_url(url) if url else None
    site = parsed[0] if parsed else "manual"
    key = url.strip() or hashlib.sha1(text.encode()).hexdigest()
    return {
        "id": _job_id(site, key),
        "site": site,
        "title": title.strip() or "Pasted job",
        "company": company.strip() or "Unknown",
        "location": location.strip(),
        "remote": 0,
        "url": url.strip(),
        "salary_text": None,
        "date_posted": None,
        "description": (text or "")[:_DESC_CAP],
    }
