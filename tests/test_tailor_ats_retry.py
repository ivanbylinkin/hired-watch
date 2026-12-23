"""The ATS check drives tailor_resume's bounded retry loop.

Renders are stubbed (no pandoc/weasyprint); only _generate and the ATS gate are
exercised. Verifies: a low-scoring first draft whose gaps are fixable triggers
exactly one regeneration and ships the improved draft; a draft with no fixable
gaps never retries even if it scores low; and the ATS score rides the summary.
"""
from jobwatch.infrastructure import tailoring as tailor

_MASTER = """\
# Jane Doe
jane.doe@example.com • (555) 123-4567

## Skills
**Backend:** Python, Kubernetes, Terraform, PostgreSQL

## Experience
### Senior Backend Engineer — Acme
- Built Python microservices on Kubernetes with Terraform and CI/CD.

## Education
BS Computer Science
"""

_JOB = {
    "id": "j1", "company": "Example Corp", "title": "Backend Engineer",
    "description": "Python, Kubernetes, Terraform, PostgreSQL, CI/CD required.",
}

_WEAK = """\
# Jane Doe
jane.doe@example.com • (555) 123-4567

## Skills
**Backend:** Python

## Experience
### Backend Engineer — Acme
- Wrote Python.

## Education
BS CS
"""

_STRONG = """\
# Jane Doe
jane.doe@example.com • (555) 123-4567

## Skills
**Backend:** Python, Kubernetes, Terraform, PostgreSQL

## Experience
### Backend Engineer — Acme
- Built Python microservices on Kubernetes with Terraform, CI/CD, PostgreSQL.

## Education
BS CS
"""


def _stub_renders(monkeypatch):
    monkeypatch.setattr(tailor, "render_pdf",
                        lambda md, pdf, css_name="resume.css":
                        (pdf.write_bytes(b"%PDF-1.4"), True)[1])
    monkeypatch.setattr(tailor, "render_docx",
                        lambda md, docx: (docx.write_bytes(b"docx"), True)[1])
    # PDF text extraction can't read the dummy bytes; force a stable value so
    # the extractability advisory doesn't depend on pypdf internals.
    monkeypatch.setattr(tailor, "_pdf_text", lambda p: "extracted resume text")
    monkeypatch.setattr(tailor, "_page_count", lambda p: 1)


def test_fixable_low_score_triggers_one_retry(monkeypatch):
    _stub_renders(monkeypatch)
    calls = []

    def fake_generate(job, resume_text, max_pages, user_id, revision_note=""):
        calls.append(revision_note)
        return (_WEAK if len(calls) == 1 else _STRONG), ""

    monkeypatch.setattr(tailor, "_generate", fake_generate)
    monkeypatch.setattr(tailor.config, "ATS_MAX_RETRIES", 1)
    # High bar so the keyword-thin first draft is forced through the gate.
    monkeypatch.setattr(tailor.config, "ATS_MIN_SCORE", 90)

    pdf, docx, summary = tailor.tailor_resume(_JOB, _MASTER, "u1", 1)

    assert pdf is not None and docx is not None
    assert len(calls) == 2                     # first draft + one retry
    assert "ATS FIX NEEDED" in calls[1]        # gaps fed back into the retry
    assert "ATS score:" in summary


def test_no_fixable_gaps_does_not_retry(monkeypatch):
    _stub_renders(monkeypatch)
    calls = []

    # Master lacks the JD's keywords, so a low score has no honest fix -> no
    # point spending an LLM retry.
    bare_master = "# Jane Doe\n\n## Experience\n- Did stuff.\n"

    def fake_generate(job, resume_text, max_pages, user_id, revision_note=""):
        calls.append(revision_note)
        return "# Jane Doe\n\n## Experience\n- Did stuff.\n", ""

    monkeypatch.setattr(tailor, "_generate", fake_generate)
    monkeypatch.setattr(tailor.config, "ATS_MAX_RETRIES", 1)
    monkeypatch.setattr(tailor.config, "ATS_MIN_SCORE", 75)

    pdf, _docx, summary = tailor.tailor_resume(_JOB, bare_master, "u1", 1)

    assert pdf is not None
    assert len(calls) == 1                     # never retried
    assert "ATS score:" in summary
