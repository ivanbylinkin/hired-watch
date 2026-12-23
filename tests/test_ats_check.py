"""Unit tests for the deterministic ATS check (infrastructure/ats_check.py).

No LLM, no render — pure scoring/keyword logic, so these run fast and pin the
behavior the tailoring retry loop depends on: high score for a clean, keyword-
matched resume; fixable-vs-unfixable classification driving whether a retry is
even worth an LLM call.
"""
from jobwatch.infrastructure import ats_check

_MASTER = """\
# Jane Doe
jane.doe@example.com • (555) 123-4567 • San Francisco, CA

## Skills
**Backend:** Python, Django, PostgreSQL, Kubernetes, Terraform
**Frontend:** React, TypeScript

## Experience
### Senior Backend Engineer — Acme
San Francisco, CA • Jan 2020 – Present

- Built Python microservices on Kubernetes serving 2M requests/day.
- Owned CI/CD pipelines and Terraform infrastructure-as-code.

## Education
BS Computer Science, State University
"""

_JOB = {
    "title": "Senior Backend Engineer",
    "company": "Example Corp",
    "description": ("We need a backend engineer strong in Python, Kubernetes, "
                    "and Terraform to build and operate microservices. "
                    "PostgreSQL and CI/CD experience required."),
}


def test_clean_matched_resume_scores_high_and_has_no_fixable_gaps():
    good = """\
# Jane Doe
jane.doe@example.com • (555) 123-4567

## Skills
**Backend:** Python, Kubernetes, Terraform, PostgreSQL

## Experience
### Senior Backend Engineer — Acme
- Built Python microservices on Kubernetes; owned Terraform and CI/CD.
- Ran PostgreSQL at scale.

## Education
BS Computer Science
"""
    r = ats_check.report(good, pdf_text=good, job=_JOB, master_md=_MASTER)
    assert r.score >= 85
    assert not r.has_fixable_gaps
    assert r.revision_note() == ""


def test_missing_keywords_present_in_master_are_flagged_fixable():
    # Drops Kubernetes/Terraform/PostgreSQL that both the JD and master have.
    weak = """\
# Jane Doe
jane.doe@example.com • (555) 123-4567

## Skills
**Backend:** Python

## Experience
### Backend Engineer — Acme
- Wrote some Python.

## Education
BS Computer Science
"""
    r = ats_check.report(weak, pdf_text=weak, job=_JOB, master_md=_MASTER)
    assert r.has_fixable_gaps
    assert any("kubernetes" in k for k in r.missing_keywords)
    assert any("terraform" in k for k in r.missing_keywords)
    note = r.revision_note()
    assert "ATS FIX NEEDED" in note and "terraform" in note.lower()


def test_missing_contact_is_reported_but_not_a_fixable_gap():
    # Neither draft nor master has contact info -> unfixable, no LLM retry.
    master_no_contact = _MASTER.replace(
        "jane.doe@example.com • (555) 123-4567 • San Francisco, CA", "")
    draft = """\
# Jane Doe

## Skills
**Backend:** Python, Kubernetes, Terraform, PostgreSQL

## Experience
### Senior Backend Engineer — Acme
- Built Python microservices on Kubernetes with Terraform and CI/CD, PostgreSQL.

## Education
BS Computer Science
"""
    r = ats_check.report(draft, pdf_text=draft, job=_JOB,
                         master_md=master_no_contact)
    assert not r.has_fixable_gaps  # contact can't be invented -> no retry
    assert any("email" in u for u in r.unfixable)
    assert any("phone" in u for u in r.unfixable)


def test_missing_section_fixable_only_when_master_has_it():
    no_edu_draft = """\
# Jane Doe
jane.doe@example.com • (555) 123-4567

## Skills
**Backend:** Python, Kubernetes, Terraform, PostgreSQL

## Experience
### Senior Backend Engineer — Acme
- Built Python microservices on Kubernetes with Terraform, CI/CD, PostgreSQL.
"""
    # master HAS Education -> fixable
    r = ats_check.report(no_edu_draft, pdf_text=no_edu_draft, job=_JOB,
                         master_md=_MASTER)
    assert "Education" in r.missing_sections
    # master LACKS Education -> not the tailor's fault -> not fixable
    master_no_edu = _MASTER.split("## Education")[0]
    r2 = ats_check.report(no_edu_draft, pdf_text=no_edu_draft, job=_JOB,
                          master_md=master_no_edu)
    assert "Education" not in r2.missing_sections


def test_hostile_constructs_detected_and_penalized():
    hostile = """\
# Jane Doe
jane.doe@example.com • (555) 123-4567

## Skills

| Skill | Level |
|-------|-------|
| Python | Expert |

![headshot](me.png)

<div>Experience</div>
"""
    r = ats_check.report(hostile, pdf_text=hostile, job=_JOB, master_md=_MASTER)
    assert "tables" in r.hostile
    assert "images" in r.hostile
    assert "HTML tags" in r.hostile
    assert r.has_fixable_gaps
    assert "no tables" in r.revision_note()


def test_empty_job_description_does_not_penalize_keywords():
    resume = """\
# Jane Doe
jane.doe@example.com • (555) 123-4567

## Skills
**Backend:** Python

## Experience
### Engineer — Acme
- Did work.

## Education
BS CS
"""
    r = ats_check.report(resume, pdf_text=resume,
                         job={"title": "", "description": ""}, master_md=_MASTER)
    # full keyword weight awarded, no keyword-driven retry
    assert not r.missing_keywords
    assert any("no job description" in l for l in r.lines)


def test_unextractable_pdf_is_advisory_not_fixable():
    resume = """\
# Jane Doe
jane.doe@example.com • (555) 123-4567

## Skills
**Backend:** Python, Kubernetes, Terraform, PostgreSQL

## Experience
### Senior Backend Engineer — Acme
- Built Python microservices on Kubernetes, Terraform, CI/CD, PostgreSQL.

## Education
BS CS
"""
    r = ats_check.report(resume, pdf_text="", job=_JOB, master_md=_MASTER)
    assert any("PDF" in u for u in r.unfixable)
    assert not r.has_fixable_gaps
