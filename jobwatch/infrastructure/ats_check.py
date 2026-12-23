"""Deterministic ATS (applicant-tracking-system) check for tailored resumes.

No LLM — pure string/regex work, so it runs on every tailor for free and can
never charge against the per-user LLM budget. It scores the tailored resume
0-100 on the things a real ATS parser actually cares about:

  - a parseable contact line (email + phone the parser can regex out)
  - the standard section headings ATS parsers key on (Skills / Experience /
    Education)
  - keyword coverage against the job posting (the resume-vs-JD term match that
    keyword-filter ATSes rank on)
  - absence of ATS-hostile constructs (Markdown tables, images, raw HTML) that
    multi-column / table parsers mangle

`report()` returns an AtsReport. The tailoring loop (infrastructure/tailoring.py)
uses `.score` for the pass/fail gate and `.revision_note()` for the regeneration
prompt — but only the FIXABLE deficits (missing sections/keywords that exist in
the master resume, hostile constructs to strip) go into that note. Deficits a
regeneration can't repair (a missing email the master never had, an
unextractable PDF) are surfaced in `.lines` for the user but deliberately
excluded from `has_fixable_gaps`, so a low score with only unfixable causes
never burns an LLM retry.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

# Contact regexes are deliberately loose — an ATS parser is loose too. We only
# care whether *something* email-shaped / phone-shaped is present for it to grab.
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE_RE = re.compile(
    r"(?<!\d)(?:\+?\d{1,3}[\s.-]?)?(?:\(?\d{3}\)?[\s.-]?)\d{3}[\s.-]?\d{4}(?!\d)")

# Standard section headings, keyed by canonical name -> synonyms an ATS treats
# as the same section. Matched against Markdown heading lines only.
_SECTIONS = {
    "Skills": ("skills", "technical skills", "core competencies", "technologies"),
    "Experience": ("experience", "work experience", "employment",
                   "professional experience", "work history"),
    "Education": ("education", "academic background"),
}

# Words that carry no matching signal in a JD — stopwords plus job-posting
# boilerplate ("responsibilities", "candidate", "team") that appear in almost
# every posting and would dilute keyword coverage toward meaninglessness.
_STOP = frozenset("""
a an the and or but if then else for to of in on at by with from as is are was
were be been being this that these those it its we you they he she our your their
will would can could should may might must have has had do does did not no nor so
than too very just about into over under again further once here there all any both
each few more most other some such only own same s t don should now
job role position candidate applicant company team work working experience
responsibilities responsibility requirements required qualifications qualified
preferred plus strong ability able skills skill years year including include
across using use used etc our we you your their they who what when where why how
opportunity opportunities looking seeking join help build building make making
new great excellent good best world class leading fast paced environment
""".split())

# Markers of ATS-hostile layout that survive Markdown -> PDF and confuse
# table/column parsers.
_TABLE_SEP_RE = re.compile(r"^\s*\|?[\s:|-]*-{3,}[\s:|-]*\|", re.M)
_IMAGE_RE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_HTML_TAG_RE = re.compile(r"<(?!--)(/?[a-zA-Z][a-zA-Z0-9]*)(\s[^>]*)?>")

# Internal +/./#/- allowed (c++, node.js, ci-cd) but a token must start and end
# on an alphanumeric so trailing punctuation ("microservices.") is dropped.
_WORD_RE = re.compile(r"[a-z0-9]+(?:[+.#-]+[a-z0-9]+)*[+#]*")

# Score weights (sum to 100). Keyword coverage dominates because it's the
# single most tailoring-controllable ATS factor.
_W_EMAIL = 10
_W_PHONE = 10
_W_SKILLS = 10
_W_EXPERIENCE = 10
_W_EDUCATION = 5
_W_CLEAN = 15          # no hostile constructs
_W_KEYWORDS = 40       # scaled by coverage fraction

# JD terms to extract / how many missing keywords to name in a retry note.
_MAX_JD_TERMS = 30
_MAX_NOTE_KEYWORDS = 8
_MIN_TERM_LEN = 3


@dataclass
class AtsReport:
    score: int
    lines: list[str] = field(default_factory=list)   # human-readable check log
    missing_sections: list[str] = field(default_factory=list)   # absent AND in master
    missing_keywords: list[str] = field(default_factory=list)   # in JD∩master, not resume
    hostile: list[str] = field(default_factory=list)            # tables/images/html found
    unfixable: list[str] = field(default_factory=list)          # report-only notes

    @property
    def has_fixable_gaps(self) -> bool:
        """True iff a regeneration could plausibly raise the score."""
        return bool(self.missing_sections or self.missing_keywords or self.hostile)

    def summary_line(self) -> str:
        """One-liner for the ntfy body / stored summary."""
        return f"ATS score: {self.score}/100"

    def revision_note(self) -> str:
        """Prompt appendix listing ONLY the regeneration-fixable gaps. Empty
        string when there's nothing regeneration can fix (caller must not
        retry in that case)."""
        if not self.has_fixable_gaps:
            return ""
        parts = ["\n\n━━━ ATS FIX NEEDED ━━━",
                 "Your previous draft scored poorly on an automated "
                 "applicant-tracking-system check. Fix these WITHOUT inventing "
                 "anything (RULE 0 still applies — every term must come from the "
                 "master resume):"]
        if self.missing_sections:
            parts.append(
                "- Add these standard section headings (they exist in the "
                f"master resume): {', '.join(self.missing_sections)}.")
        if self.missing_keywords:
            parts.append(
                "- These terms appear in BOTH the job posting and the master "
                "resume but are missing from your draft — work the relevant "
                f"ones in verbatim where the master supports them: "
                f"{', '.join(self.missing_keywords)}.")
        if self.hostile:
            parts.append(
                "- Remove ATS-hostile formatting (%s). Use only plain headings "
                "and Markdown bullet lists — no tables, images, or raw HTML."
                % ", ".join(self.hostile))
        return "\n".join(parts)


def _norm(text: str) -> str:
    return (text or "").lower()


def _word_set(text: str) -> set[str]:
    return set(_WORD_RE.findall(_norm(text)))


def _content_terms(text: str) -> list[str]:
    """Unigrams + bigrams of `text`, stopwords/short tokens dropped, in order
    of first appearance (dedup preserved)."""
    words = [w for w in _WORD_RE.findall(_norm(text))
             if len(w) >= _MIN_TERM_LEN and w not in _STOP]
    seen: set[str] = set()
    terms: list[str] = []
    for i, w in enumerate(words):
        if w not in seen:
            seen.add(w)
            terms.append(w)
        # bigram — cheap way to catch "machine learning", "ci cd" that no ATS
        # keyword filter would split on
        if i + 1 < len(words):
            bg = f"{w} {words[i + 1]}"
            if bg not in seen:
                seen.add(bg)
                terms.append(bg)
    return terms


def extract_jd_terms(job: dict) -> list[str]:
    """The most salient content terms from the posting (title weighted first),
    capped at _MAX_JD_TERMS. Deterministic frequency-ish ranking: title terms
    lead, then description terms by first appearance."""
    title = job.get("title", "")
    desc = job.get("description", "")
    ordered = _content_terms(title) + _content_terms(desc)
    out: list[str] = []
    seen: set[str] = set()
    for t in ordered:
        if t not in seen:
            seen.add(t)
            out.append(t)
        if len(out) >= _MAX_JD_TERMS:
            break
    return out


def _present(term: str, haystack_words: set[str], haystack_text: str) -> bool:
    """A term counts as present if it's a known token (unigram), appears as a
    substring (exact bigram / hyphenated form), or — for a bigram — both of its
    component words appear somewhere. The last case mirrors how a keyword-filter
    ATS matches: it doesn't require the two words to be adjacent."""
    if term in haystack_words:
        return True
    if " " not in term:
        return False
    if term in haystack_text:
        return True
    return all(w in haystack_words for w in term.split(" "))


def report(tailored_md: str, pdf_text: str, job: dict,
           master_md: str = "") -> AtsReport:
    """Score a tailored resume for ATS-friendliness.

    `pdf_text` is best-effort text extracted from the rendered PDF (empty string
    if extraction failed — that is reported, never retried, since a failed
    render is not something regeneration fixes). Scoring runs off the Markdown,
    which is always available; `pdf_text` only drives the "is the PDF actually
    text-extractable" advisory.
    """
    md = tailored_md or ""
    md_norm = _norm(md)
    md_words = _word_set(md)
    lines: list[str] = []
    unfixable: list[str] = []
    score = 0

    # --- contact -----------------------------------------------------------
    has_email = bool(_EMAIL_RE.search(md))
    has_phone = bool(_PHONE_RE.search(md))
    score += _W_EMAIL if has_email else 0
    score += _W_PHONE if has_phone else 0
    lines.append(("✓" if has_email else "⚠") + " email address"
                  + ("" if has_email else " — not found (an ATS can't route you)"))
    lines.append(("✓" if has_phone else "⚠") + " phone number"
                  + ("" if has_phone else " — not found"))
    # Missing contact is unfixable by regeneration: the tailorer copies it
    # verbatim from the master and can't invent it (RULE 0). Only flag as a
    # user-facing action when the MASTER also lacks it.
    master_norm = _norm(master_md)
    if not has_email and not _EMAIL_RE.search(master_md or ""):
        unfixable.append("add an email address to your saved resume")
    if not has_phone and not _PHONE_RE.search(master_md or ""):
        unfixable.append("add a phone number to your saved resume")

    # --- section headings --------------------------------------------------
    heading_text = "\n".join(
        l.strip("#").strip().lower()
        for l in md.splitlines() if l.lstrip().startswith("#"))
    missing_sections: list[str] = []
    for canon, syns in _SECTIONS.items():
        present = any(re.search(rf"\b{re.escape(s)}\b", heading_text) for s in syns)
        weight = {"Skills": _W_SKILLS, "Experience": _W_EXPERIENCE,
                  "Education": _W_EDUCATION}[canon]
        if present:
            score += weight
            lines.append(f"✓ {canon} section")
        else:
            lines.append(f"⚠ {canon} section — missing")
            # Only a FIXABLE gap if the master actually has that section to
            # draw from; otherwise it's a master-resume gap, not a tailor bug.
            if any(re.search(rf"\b{re.escape(s)}\b", master_norm) for s in syns):
                missing_sections.append(canon)

    # --- ATS-hostile constructs -------------------------------------------
    hostile: list[str] = []
    if _TABLE_SEP_RE.search(md):
        hostile.append("tables")
    if _IMAGE_RE.search(md):
        hostile.append("images")
    if _HTML_TAG_RE.search(md):
        hostile.append("HTML tags")
    if hostile:
        lines.append("⚠ ATS-hostile formatting: " + ", ".join(hostile))
    else:
        score += _W_CLEAN
        lines.append("✓ single-column, no tables/images/HTML")

    # --- keyword coverage --------------------------------------------------
    jd_terms = extract_jd_terms(job)
    missing_keywords: list[str] = []
    if not jd_terms:
        # No posting text to match against — don't penalize; award full weight.
        score += _W_KEYWORDS
        lines.append("✓ keyword coverage — no job description to match")
    else:
        hit = [t for t in jd_terms if _present(t, md_words, md_norm)]
        coverage = len(hit) / len(jd_terms)
        score += round(_W_KEYWORDS * coverage)
        # Missing terms that the master resume DOES contain are safe to add
        # (honest) — those are the only ones worth feeding to a retry.
        master_words = _word_set(master_md)
        missing_keywords = [
            t for t in jd_terms
            if not _present(t, md_words, md_norm)
            and _present(t, master_words, master_norm)
        ][:_MAX_NOTE_KEYWORDS]
        mark = "✓" if coverage >= 0.7 else "⚠"
        detail = f"\n  ⚠ missing (in your master): {', '.join(missing_keywords)}" \
            if missing_keywords else ""
        lines.append(f"{mark} keyword coverage {round(coverage * 100)}% "
                     f"of the posting{detail}")

    # --- PDF text-extractability (advisory only) --------------------------
    if pdf_text.strip():
        lines.append("✓ PDF text is machine-readable")
    else:
        lines.append("⚠ could not extract text from the PDF — an image-only "
                     "PDF is invisible to an ATS")
        # Not fixable by regeneration (render/extraction issue); report only.
        unfixable.append("PDF text was not extractable")

    score = max(0, min(100, score))
    return AtsReport(
        score=score,
        lines=lines,
        missing_sections=missing_sections,
        missing_keywords=missing_keywords,
        hostile=hostile,
        unfixable=unfixable,
    )
