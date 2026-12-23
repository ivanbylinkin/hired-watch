"""Cross-source job dedupe fingerprint.

Every posting already carries a source-scoped id ("{site}:{id}" — see
entities.Job's docstring), so JobRepo.is_seen and insert_job's INSERT OR
IGNORE already dedupe a posting against itself within one source. They
cannot catch the same real-world job showing up from *two different*
sources (e.g. an Adzuna listing and the LinkedIn scrape of the same req) —
those arrive with different ids. This module computes a coarse
company+title+city identity key so application/poll_user.py can skip
inserting an obvious re-listing instead of showing a user the same job
twice (see JobRepo.has_recent_fingerprint).

Pure function, no I/O — domain-legal.
"""
import hashlib


def _norm(s: str | None) -> str:
    return (s or "").strip().lower()


def compute(company: str, title: str, location: str) -> str:
    """sha1 of lowercased/stripped "company|title|city".

    `location`'s first comma-separated segment approximates "city" (both
    JobSpy and Adzuna postings put city first, e.g. "Austin, TX" /
    "Austin, TX, United States"), so a differing state/country suffix
    between two sources' formatting doesn't break the match.
    """
    city = _norm(location).split(",", 1)[0].strip()
    parts = "|".join([_norm(company), _norm(title), city])
    return hashlib.sha1(parts.encode()).hexdigest()
