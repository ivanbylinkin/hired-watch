"""'Evaluate a job you found' — the paste-a-URL form and its result page.

Server-rendered in the same editorial-dark system as the rest of the app
(templates.page/nav/flash). Kept in its own module (not ui.py) because it's a
distinct one-off flow, not part of the job-ledger dashboard.
"""
from .templates import NAV_CSS, esc, flash, nav, page

_CSS = """
.wrap{max-width:760px;margin:0 auto;padding:26px 24px 80px}
.wrap h1{font-size:30px;margin:.2em 0 .1em}
.lede{color:var(--muted);margin:0 0 26px;max-width:60ch}
.checks{display:flex;gap:24px;flex-wrap:wrap;margin:22px 0}
.checks label{display:flex;align-items:center;gap:9px;font-family:var(--mono);
  font-size:12px;letter-spacing:.06em;color:var(--text);cursor:pointer}
.checks label.off{opacity:.4;cursor:default}
.actions{margin-top:26px;display:flex;gap:12px;align-items:center}
.hint{font-family:var(--mono);font-size:11px;color:var(--faint);margin-top:6px}

/* result */
.score{font-family:var(--serif);font-size:64px;line-height:1;font-weight:600}
.score .pct{font-size:26px;color:var(--muted)}
.score.hi{color:var(--ok)} .score.mid{color:var(--acc)} .score.lo{color:var(--danger)}
.rescard{border:1px solid var(--rule);padding:24px;margin:22px 0;background:var(--surface)}
.rescard h2{font-size:20px;margin:0 0 4px}
.rescard .co{font-family:var(--mono);font-size:12px;color:var(--muted);
  letter-spacing:.06em;margin-bottom:16px}
.rescard p{margin:12px 0;color:var(--text)}
.effort{font-family:var(--mono);font-size:12px;color:var(--muted);margin-top:14px}
"""


def _score_class(fit: int) -> str:
    return "hi" if fit >= 70 else "mid" if fit >= 40 else "lo"


def render_found_form(user: dict, *, url: str = "", description: str = "",
                      error: str = "", tailorable: bool = False,
                      coverable: bool = False, needs_paste: bool = False) -> str:
    """The entry form. needs_paste=True (after a failed fetch) reveals the
    description textarea and pre-fills whatever the user already typed."""
    def _check(name: str, label: str, enabled: bool) -> str:
        if not enabled:
            return (f'<label class="off" title="Enable in Settings and add a '
                    f'resume first">{esc(label)} (needs resume)</label>')
        return (f'<label><input type="checkbox" name="{name}" value="1"> '
                f'{esc(label)}</label>')

    paste_style = "" if needs_paste else "display:none"
    body = f"""
{nav(user, "found")}
<main class="wrap rise">
  <h1>Evaluate a job you found</h1>
  <p class="lede">Paste a LinkedIn or Indeed job link. We'll pull the posting,
     score it against your saved criteria, and — if you like — tailor your
     resume or draft a cover letter. It also lands in your normal dashboard.</p>
  {flash(error, "error")}
  <form method="post" action="/found">
    <label class="field">
      <span class="k">Job URL</span>
      <input type="text" name="url" value="{esc(url)}"
             placeholder="https://www.linkedin.com/jobs/view/1234567890"
             autocomplete="off" autofocus>
    </label>
    <div id="paste-wrap" style="{paste_style}">
      <label class="field">
        <span class="k">Job description (paste)</span>
        <textarea name="description" rows="12"
          placeholder="Couldn't fetch that posting automatically — paste the full job description here.">{esc(description)}</textarea>
      </label>
      <p class="hint">Optional: also paste the title / company for a cleaner record.</p>
      <label class="field"><span class="k">Title</span>
        <input type="text" name="title" autocomplete="off"></label>
      <label class="field"><span class="k">Company</span>
        <input type="text" name="company" autocomplete="off"></label>
    </div>
    <div class="checks">
      {_check("do_tailor", "Tailor my resume", tailorable)}
      {_check("do_cover", "Write a cover letter", coverable)}
    </div>
    <div class="actions">
      <button class="btn primary" type="submit">Evaluate</button>
      <a class="btn" href="/">Back to jobs</a>
    </div>
  </form>
</main>"""
    return page("Evaluate a job", body, extra_css=NAV_CSS + _CSS)


def render_found_result(user: dict, result, *, tailoring: bool = False,
                        covering: bool = False) -> str:
    """Result page for a scored found-job. `result` is an
    application.EvaluateResult with .job set."""
    job = result.job
    fit = result.fit_pct
    notes = []
    if tailoring:
        notes.append("Resume tailoring started — you'll get a notification with the PDF.")
    if covering:
        notes.append("Cover letter started — you'll get a notification with the PDF.")
    note_html = flash(" ".join(notes), "ok") if notes else ""
    apply_link = (f'<a href="{esc(job.url)}" target="_blank" rel="noopener">Open the posting →</a>'
                  if job.url else "")
    body = f"""
{nav(user, "found")}
<main class="wrap rise">
  <h1>Evaluation</h1>
  {note_html}
  <div class="rescard">
    <div class="score {_score_class(fit)}">{fit}<span class="pct">%</span> fit</div>
    <h2 style="margin-top:18px">{esc(job.title)}</h2>
    <div class="co">{esc(job.company)}{(' · ' + esc(job.location)) if job.location else ''}</div>
    <p>{esc(result.rationale)}</p>
    {f'<div class="effort">{esc(result.effort)}</div>' if result.effort else ''}
  </div>
  <p class="hint">Saved to your dashboard — filter there to find it again.</p>
  <div class="actions">
    {apply_link}
    <a class="btn" href="/found">Evaluate another</a>
    <a class="btn" href="/">Back to jobs</a>
  </div>
</main>"""
    return page("Evaluation", body, extra_css=NAV_CSS + _CSS)
