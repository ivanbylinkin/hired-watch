"""Server-rendered dashboard: the user's job ledger. Zero build step."""
import html
from datetime import date, datetime, timedelta
from string import Template
from urllib.parse import urlencode

from . import billing_ui
from .templates import NAV_CSS, nav, page

DASH_CSS = NAV_CSS + """
.subline{display:flex;align-items:baseline;gap:18px;flex-wrap:wrap;
  max-width:1060px;margin:0 auto;padding:20px 24px 0}
.subline h1{font-size:30px;margin:0}
.subline .k{position:relative;top:-2px}

/* poll status strip */
.poll{display:flex;align-items:center;gap:12px;flex-wrap:wrap;
  max-width:1060px;margin:18px auto 0;padding:12px 24px;
  font-family:var(--mono);font-size:12px;color:var(--muted);
  border-top:1px solid var(--rule);border-bottom:1px solid var(--rule)}
.dot{width:7px;height:7px;border-radius:50%;flex:none;background:var(--faint)}
.dot.ok{background:var(--ok)}
.dot.run{background:var(--acc);animation:pulse 1.1s ease-in-out infinite}
.dot.err{background:var(--danger)}
@keyframes pulse{50%{opacity:.3}}
#poll-text{flex:1;min-width:220px}
#poll-text .live{color:var(--acc)}
#poll-text .err{color:var(--danger)}
#poll-text strong{color:var(--text)}
.poll-btns{display:flex;gap:8px;flex:none;margin-left:auto}

/* search + sort toolbar */
.toolbar{display:flex;gap:16px;align-items:center;flex-wrap:wrap;
  max-width:1060px;margin:0 auto;padding:18px 24px 0}
.toolbar input[type=search]{flex:1;min-width:220px;background:transparent;
  border:none;border-bottom:1px solid var(--rule-strong);padding:8px 2px;
  font:inherit;color:var(--text);border-radius:0;-webkit-appearance:none}
.toolbar input[type=search]::placeholder{font-family:var(--serif);
  font-style:italic;color:var(--faint)}
.toolbar input[type=search]:focus{outline:none;border-bottom-color:var(--acc)}
.toolbar input[type=search]::-webkit-search-cancel-button{-webkit-appearance:none}
.toolbar .clr{font-family:var(--mono);font-size:11px;letter-spacing:.08em;
  text-transform:uppercase;color:var(--faint);flex:none}
.toolbar .clr:hover{color:var(--danger);text-decoration:none}
.sortwrap{display:flex;align-items:center;gap:9px;position:relative;flex:none}
.sortwrap select{appearance:none;-webkit-appearance:none;cursor:pointer;
  font-family:var(--mono);font-size:11px;letter-spacing:.08em;
  text-transform:uppercase;background:var(--surface);color:var(--muted);
  border:1px solid var(--rule);padding:7px 28px 7px 11px;border-radius:0}
.sortwrap::after{content:'▾';position:absolute;right:11px;top:50%;
  transform:translateY(-50%);color:var(--acc);font-size:10px;pointer-events:none}
.sortwrap select:hover{border-color:var(--acc-dim);color:var(--text)}
.sortwrap select:focus-visible{outline:none;border-color:var(--acc);color:var(--text)}

/* filter */
.filters{display:flex;gap:10px;max-width:1060px;margin:0 auto;
  padding:16px 24px 6px;flex-wrap:wrap}
.filters a{font-family:var(--mono);font-size:11px;letter-spacing:.12em;
  text-transform:uppercase;color:var(--muted);padding:6px 13px;
  border:1px solid var(--rule)}
.filters a:hover{color:var(--acc);border-color:var(--acc-dim);text-decoration:none}
.filters a.on{color:var(--acc);border-color:var(--acc-dim);background:rgba(232,163,61,.06)}
.filters a:focus-visible{outline:1px solid var(--acc);outline-offset:2px}
.filters .sep{width:1px;background:var(--rule);margin:2px 4px}
.filters .n{color:var(--faint);letter-spacing:0;margin-left:5px}
.filters a.on .n{color:var(--acc-dim)}

/* ledger — job cards, mirroring the landing "anatomy of a match" card:
   a bordered surface capped by an amber foil rule, a mono top bar, a circular
   fit badge, a Fraunces title, an italic rationale, and a divided action bar. */
.ledger{max-width:1060px;margin:18px auto 0;padding:0 24px 90px;
  display:flex;flex-direction:column;gap:18px}
.job{position:relative;background:var(--surface);
  border:1px solid var(--rule-strong);
  box-shadow:0 20px 50px -34px rgba(0,0,0,.8);
  animation:rise .5s cubic-bezier(.22,1,.36,1) backwards;
  transition:border-color .2s,box-shadow .2s}
.job:hover{border-color:var(--acc-dim);
  box-shadow:0 24px 60px -30px rgba(0,0,0,.85)}
.job::before{content:'';position:absolute;left:0;right:0;top:0;height:2px;
  background:linear-gradient(90deg,var(--acc),var(--acc-dim) 30%,transparent 72%)}
.job.lowfit::before{opacity:.32}

/* top bar: source + freshness on the left, timing on the right */
.job-top{display:flex;align-items:center;gap:10px;padding:12px 18px;
  border-bottom:1px solid var(--rule)}
.job-when{margin-left:auto;font-family:var(--mono);font-size:10.5px;
  letter-spacing:.1em;text-transform:uppercase;color:var(--faint);white-space:nowrap}

/* main: circular fit badge + title / company / meta / rationale */
.job-main{display:flex;gap:18px;padding:18px}
.fit{flex:none;width:70px;height:70px;border-radius:50%;
  display:flex;flex-direction:column;align-items:center;justify-content:center;
  border:1px solid var(--rule-strong)}
.fit b{font-family:var(--mono);font-weight:500;font-size:25px;line-height:1}
.fit .pct{display:none}
.fit .k{margin-top:3px;font-size:8px;letter-spacing:.16em}
.fit.hi{border-color:var(--acc-dim);background:rgba(232,163,61,.06)}
.fit.hi b{color:var(--acc)}
.fit.mid b{color:var(--text)}
.fit.low b{color:var(--faint)}
.jbody{flex:1;min-width:0}
.row1{display:flex;align-items:baseline;gap:12px;flex-wrap:wrap}
.title{font-family:var(--serif);font-weight:600;font-size:20px;line-height:1.25}
.title a{color:var(--text)}
.title a:hover{color:var(--acc);text-decoration:none}
.co{font-family:var(--mono);font-size:12px;letter-spacing:.03em;color:var(--muted)}
.badge{font-family:var(--mono);font-size:9.5px;letter-spacing:.1em;
  text-transform:uppercase;border:1px solid var(--rule);padding:2px 7px;
  color:var(--faint)}
.badge.fresh{color:var(--acc);border-color:var(--acc-dim);
  box-shadow:0 0 14px rgba(232,163,61,.14);background:rgba(232,163,61,.05)}
.meta{font-family:var(--mono);font-size:11.5px;letter-spacing:.03em;
  color:var(--faint);margin-top:7px}
.rat{margin-top:10px;color:#c9bfb2;font-size:14.5px;line-height:1.55;
  font-style:italic;max-width:75ch}
.eff{display:inline-block;margin-top:10px;color:var(--acc);font-size:13px;
  border-left:2px solid var(--acc-dim);padding:2px 0 2px 10px;font-style:normal}

/* tailored-doc history + status strip (sits above the action bar) */
.res{margin:0;padding:2px 18px 14px 18px;font-size:13px;display:flex;
  flex-wrap:wrap;gap:7px 16px;align-items:center}
.res a{color:var(--ok);border-bottom:1px dotted var(--ok)}
.res a:hover{text-decoration:none;border-bottom-style:solid}
.res .fail{color:var(--danger)}
.res .pend{color:var(--acc)}

/* action bar: full-width buttons divided by recessed 1px seams. The seam is
   the darker page ground (--bg) showing through a 1px grid gap, so it reads as
   a groove rather than the light outline the old rule-colored borders looked
   like. Grid keeps the seams clean on the desktop row and the mobile 2-up. */
.job-actions{display:grid;grid-auto-flow:column;grid-auto-columns:1fr;
  gap:1px;background:var(--bg);border-top:1px solid var(--bg)}
.jact{min-width:0;text-align:center;padding:12px 10px;
  font-family:var(--mono);font-size:10.5px;letter-spacing:.12em;
  text-transform:uppercase;color:var(--muted);border:none;
  background:var(--surface);cursor:pointer;
  transition:color .15s ease,background .15s ease}
.jact:hover{color:var(--acc);background:var(--surface2);text-decoration:none}
.jact.acc{color:var(--acc)}
.jact:disabled{opacity:.5;cursor:default;background:var(--surface)}

.empty{text-align:center;padding:90px 0 60px}
.empty h2{font-style:italic;font-size:30px;color:var(--muted);margin:0 0 10px}
.empty p{color:var(--faint);font-family:var(--mono);font-size:12px;
  letter-spacing:.06em;margin:0}
.empty a{color:var(--acc)}

@media (max-width:620px){
  .job-main{gap:14px;padding:16px}
  .fit{width:58px;height:58px}.fit b{font-size:20px}
  /* wrap to a 2-up grid; a lone trailing button spans the full width */
  .job-actions{grid-auto-flow:row;grid-template-columns:1fr 1fr}
  .job-actions .jact:last-child:nth-child(odd){grid-column:1 / -1}
  .poll-btns{margin-left:0}
  .toolbar input[type=search]{flex:1 1 100%;min-width:0}
  .toolbar{row-gap:12px}
}
"""

_PAGE = Template("""
$nav$banner
<div class="subline rise">
  <h1>The ledger</h1>
  <span class="k">$context</span>
</div>
<div class="poll" id="pollstatus">
  <span class="dot" id="poll-dot"></span>
  <span id="poll-text">checking poll status&hellip;</span>
  <span class="poll-btns" id="poll-btns"></span>
</div>
<form class="toolbar" method="get" action="/" role="search">
  $hidden
  <input type="search" name="q" value="$q" aria-label="search postings"
         placeholder="search title, company, location&hellip;">
  $clear
  <label class="sortwrap"><span class="k">sort</span>
    <select name="sort" aria-label="sort order"
            onchange="this.form.submit()">$sort_options</select>
  </label>
  <button class="btn small" type="submit">Search</button>
</form>
<div class="filters">$tabs</div>
<main class="ledger">
$rows
</main>
<footer style="max-width:1060px;margin:8px auto 0;padding:20px 24px 40px;
  font-family:var(--mono);font-size:11px;letter-spacing:.1em;
  text-transform:uppercase;color:var(--faint)">
  <a href="/terms" style="color:var(--faint)">Terms</a>
  <span style="margin:0 10px">&middot;</span>
  <a href="/privacy" style="color:var(--faint)">Privacy</a>
</footer>
<script>
async function requestDoc(path, id, btn) {
  btn.disabled = true;
  btn.textContent = 'Requesting…';
  try {
    const r = await fetch(path + encodeURIComponent(id), {method: 'POST'});
    if (r.ok) {
      btn.textContent = 'In progress… refresh soon';
    } else {
      btn.textContent = 'Failed: ' + await r.text();
      btn.disabled = false;
    }
  } catch(e) {
    btn.textContent = 'Request failed';
    btn.disabled = false;
  }
}
function tailorJob(id, btn) { return requestDoc('/tailor/', id, btn); }
function coverJob(id, btn) { return requestDoc('/cover/', id, btn); }
async function pollPost(path) {
  try { await fetch(path, {method: 'POST'}); } catch (e) {}
  await upd();
}
async function skipUntil() {
  const d = document.getElementById('skip-date').value;
  if (!d) return;
  await pollPost('/poll/skip/until?until=' + encodeURIComponent(d));
}
function setDot(cls) { document.getElementById('poll-dot').className = 'dot ' + cls; }
async function upd() {
  try {
    const r = await fetch('/status');
    if (!r.ok) return;
    const s = await r.json();
    const txt = document.getElementById('poll-text');
    const btns = document.getElementById('poll-btns');
    if (s.state === 'running') {
      setDot('run');
      txt.innerHTML = '<span class="live">polling — ' + s.phase +
        '</span> · new: ' + s.new_jobs + ' · scored: ' + s.scored +
        ' · notified: ' + s.notified +
        (s.deferred || s.deferred_searches
          ? ' · next poll: ' + (s.deferred_searches ? s.deferred_searches + ' searches' : '') +
            (s.deferred && s.deferred_searches ? ' + ' : '') +
            (s.deferred ? s.deferred + ' jobs' : '')
          : '');
      btns.innerHTML = '<button class="btn small danger" onclick="pollPost(\\'/poll/skip/current\\')">⏭ skip this poll</button>';
    } else {
      let msg = s.finished
        ? 'last poll ' + s.finished.replace('T', ' ') +
          ' · found ' + s.new_jobs + ' new, notified ' + s.notified
        : 'no poll yet — first runs ~10s after boot';
      if (s.deferred || s.deferred_searches) {
        let parts = [];
        if (s.deferred_searches) parts.push(s.deferred_searches + ' searches');
        if (s.deferred) parts.push(s.deferred + ' scored-queue jobs');
        msg += ' · <strong>' + parts.join(' + ') + ' queued</strong>' +
          ' — we process up to ' + s.job_cap + ' jobs per poll;' +
          ' the next batch runs next poll';
      }
      if (s.paused) msg += ' · <strong>polling paused</strong> — resume anytime';
      else if (s.skipping) msg += ' · <strong>polling skipped until ' +
        (s.skip_until || '').replace('T', ' ') + '</strong>';
      else msg += ' · every ' + s.poll_minutes + ' min';
      if (s.error) msg += ' · <span class="err">⚠ ' + s.error + '</span>';
      setDot(s.error ? 'err' : (s.skipping ? '' : 'ok'));
      txt.innerHTML = msg;
      if (s.skipping) {
        btns.innerHTML =
          '<button class="btn small" onclick="pollPost(\\'/poll/resume\\')">▶ resume now</button>';
      } else {
        btns.innerHTML =
          '<button class="btn small" onclick="pollPost(\\'/poll/skip/next\\')">⏭⏭ skip next</button>' +
          '<input type="date" id="skip-date" class="btn small">' +
          '<button class="btn small" onclick="skipUntil()">skip until date</button>' +
          '<button class="btn small" onclick="pollPost(\\'/poll/pause\\')">⏸ pause</button>';
      }
    }
  } catch (e) {}
}
upd(); setInterval(upd, 5000);
</script>
""")


FRESH_HOURS = 48

# key -> (label, sort key fn, reverse). Applied in Python after the SQL fetch;
# per-user job lists are small (<=500 rows) so this is cheap and lets "prime"
# sort on the computed freshness flag.
SORTS = {
    "found": ("found · newest",
              lambda j: str(j.get("first_seen") or ""), True),
    "posted": ("posted · newest", None, True),
    "posted_asc": ("posted · oldest", None, False),
    "fit": ("best fit", lambda j: j.get("score") or 0, True),
    "prime": ("prime time first",
              lambda j: (bool(j.get("fresh")), j.get("score") or 0), True),
}


def is_fresh(d: str | None) -> bool:
    """Posted less than FRESH_HOURS ago. Date-only strings count today and
    yesterday as fresh (no time-of-day to compare against)."""
    if not d:
        return False
    s = str(d)
    try:
        if "T" in s:
            dt = datetime.fromisoformat(s)
            now = datetime.now(dt.tzinfo) if dt.tzinfo else datetime.now()
            return now - dt < timedelta(hours=FRESH_HOURS)
        return (date.today() - date.fromisoformat(s[:10])).days < 2
    except (ValueError, TypeError):
        return False


def sort_jobs(jobs: list[dict], sort: str) -> list[dict]:
    label, key, reverse = SORTS.get(sort) or SORTS["found"]
    if key is None:  # posted date; jobs without one always sink to the bottom
        jobs.sort(key=lambda j: str(j.get("first_seen") or ""), reverse=True)
        jobs.sort(key=lambda j: (j.get("date_posted") is not None,
                                 str(j.get("date_posted") or "")),
                  reverse=True)
        if not reverse:  # oldest first, but None-dated still last
            jobs.sort(key=lambda j: (j.get("date_posted") is None,
                                     str(j.get("date_posted") or "")))
    else:
        jobs.sort(key=key, reverse=reverse)
    return jobs


def _qs(cur: dict, **overrides) -> str:
    params = dict(cur)
    params.update(overrides)
    if params["sort"] == "found":
        del params["sort"]
    for k in ("q", "tailored", "fresh"):
        if not params[k]:
            del params[k]
    return "/?" + urlencode(params)


def _age(d: str | None) -> str | None:
    if not d:
        return None
    try:
        dt = datetime.fromisoformat(str(d)).date() if "T" in str(d) \
            else date.fromisoformat(str(d)[:10])
        days = (date.today() - dt).days
        return "posted today" if days <= 0 else f"posted {days}d ago"
    except (ValueError, TypeError):
        return None


def _first_seen(ts: str | None) -> str:
    return f"found {ts[:16].replace('T', ' ')}" if ts else ""


def _fit_class(score: int) -> str:
    return "hi" if score >= 85 else ("mid" if score >= 70 else "low")


def _doc_strip(job: dict, history: list[dict] | None = None) -> str:
    """The informational strip above the action bar: links to any already-
    generated tailored resume / cover-letter files (pdf · docx · edit) plus
    any in-progress / failed status. The action buttons themselves live in the
    divided action bar (_action_btns)."""
    st = job.get("tailor_status")
    cst = job.get("cover_status")
    history = history or []
    resume_history = [h for h in history if h.get("kind", "resume") != "cover"]
    cover_history = [h for h in history if h.get("kind") == "cover"]
    parts = []

    for entry in history:
        fname = html.escape(entry["filename"])
        ts = (entry.get("created_at") or "")[:16].replace("T", " ")
        kind_label = ("Cover letter" if entry.get("kind") == "cover"
                      else "Tailored resume")
        label = f'{kind_label} — {ts}' if ts else kind_label
        line = f'<span>📄 <a href="/pdf/{fname}">{label}</a>'
        docx_fname = entry.get("docx_filename")
        if docx_fname:
            line += f' · <a href="/docx/{html.escape(docx_fname)}">docx</a>'
        line += f' · <a href="/edit/{fname}">edit</a>'
        parts.append(line + '</span>')

    if st == "requested":
        parts.append('<span class="pend">Tailoring in progress…</span>')
    elif st == "failed" and not resume_history:
        parts.append('<span class="fail">Tailoring failed</span>')
    if cst == "requested":
        parts.append('<span class="pend">Cover letter in progress…</span>')
    elif cst == "failed" and not cover_history:
        parts.append('<span class="fail">Cover letter failed</span>')

    if not parts:
        return ""
    return '<div class="res">' + ''.join(parts) + '</div>'


def _action_btns(job: dict, tailorable: bool,
                 history: list[dict] | None = None,
                 coverable: bool = False) -> str:
    """The tailor / cover-letter buttons for the divided action bar, styled as
    .jact items (the amber Open-posting link is prepended by the caller). None
    when the user's plan can't tailor — the bar then holds only Open posting."""
    st = job.get("tailor_status")
    cst = job.get("cover_status")
    jid = html.escape(job["id"])
    history = history or []
    resume_history = [h for h in history if h.get("kind", "resume") != "cover"]
    cover_history = [h for h in history if h.get("kind") == "cover"]
    btns = []

    if tailorable and st != "requested":
        label = "⟳ Re-tailor" if resume_history \
            else ("Retry" if st == "failed" else "Tailor résumé")
        btns.append(f'<button class="jact acc" onclick="tailorJob(\'{jid}\', this)">{label}</button>')
    if coverable and cst != "requested":
        label = "⟳ New cover letter" if cover_history \
            else ("Retry cover letter" if cst == "failed" else "Cover letter")
        btns.append(f'<button class="jact" onclick="coverJob(\'{jid}\', this)">{label}</button>')
    return "".join(btns)


def render_dashboard(user: dict, jobs: list[dict], min_fit: int,
                     tailorable: bool,
                     tailor_history: dict[str, list[dict]] | None = None,
                     needs_setup: bool = False,
                     coverable: bool = False,
                     sort: str = "found", q: str = "",
                     tailored: bool = False, fresh_only: bool = False,
                     banner_html: str = "") -> str:
    if sort not in SORTS:
        sort = "found"
    cur = {"min": min_fit, "sort": sort, "q": q,
           "tailored": int(tailored), "fresh": int(fresh_only)}
    link = lambda label, on, **over: (
        f'<a class="{"on" if on else ""}" '
        f'href="{html.escape(_qs(cur, **over))}">'
        f'{label}</a>')
    fresh_count = sum(1 for j in jobs if j.get("fresh"))
    fresh_label = ("⚡ prime time"
                   + (f'<span class="n">{fresh_count}</span>'
                      if fresh_count and not fresh_only else ""))
    tabs = (link("notified only", min_fit, min=70)
            + link("all scores", not min_fit, min=0)
            + '<span class="sep"></span>'
            + link(fresh_label, fresh_only, fresh=int(not fresh_only))
            + link("tailored", tailored, tailored=int(not tailored)))
    sort_options = "".join(
        f'<option value="{k}"{" selected" if k == sort else ""}>{label}</option>'
        for k, (label, _, _) in SORTS.items())
    hidden = "".join(
        f'<input type="hidden" name="{k}" value="{v}">'
        for k, v in (("min", min_fit), ("tailored", int(tailored)),
                     ("fresh", int(fresh_only))))
    clear = (f'<a class="clr" href="{html.escape(_qs(cur, q=""))}">✕ clear</a>'
             if q else "")

    # subline mirrors every active filter so the count is never mysterious
    context = [f"{len(jobs)} postings", f"min fit {min_fit}%"]
    if q:
        context.append(f"“{html.escape(q)}”")
    if fresh_only:
        context.append("⚡ prime time")
    if tailored:
        context.append("tailored only")
    if sort != "found":
        context.append(f"by {SORTS[sort][0]}")

    rows = []
    for i, j in enumerate(jobs):
        e = lambda k: html.escape(str(j.get(k) or ""))
        meta = " · ".join(x for x in [
            e("location") or None, "remote" if j.get("remote") else None,
            e("salary_text") or None,
            _first_seen(j.get("first_seen")),
        ] if x)
        when = _age(j.get("date_posted")) or ""
        fit_cls = _fit_class(j["score"])
        hist = (tailor_history or {}).get(j["id"])
        fresh_pill = ('<span class="badge fresh" title="posted in the last 48h '
                      '— prime time to apply">⚡ prime time</span>'
                      if j.get("fresh") else "")
        open_btn = (f'<a class="jact" href="{e("url")}" target="_blank" '
                    f'rel="noopener">Open posting</a>')
        actions = open_btn + _action_btns(j, tailorable, hist, coverable)
        delay = min(i * 35, 420)
        rows.append(f"""<article class="job{' lowfit' if fit_cls == 'low' else ''}" style="animation-delay:{delay}ms">
  <div class="job-top">
    <span class="badge">{e('site')}</span>
    {fresh_pill}
    <span class="job-when">{when}</span>
  </div>
  <div class="job-main">
    <div class="fit {fit_cls}"><b>{j['score']}</b><span class="k">fit</span></div>
    <div class="jbody">
      <div class="row1">
        <span class="title"><a href="{e('url')}" target="_blank" rel="noopener">{e('title')}</a></span>
        <span class="co">{e('company')}</span>
      </div>
      <div class="meta">{meta}</div>
      <div class="rat">{e('rationale')}</div>
      {f'<div class="eff">{e("effort")}</div>' if j.get('effort') else ''}
    </div>
  </div>
  {_doc_strip(j, hist)}
  <div class="job-actions">{actions}</div>
</article>""")

    filtered = q or tailored or fresh_only
    body = _PAGE.safe_substitute(
        nav=nav(user, "jobs"),
        banner=banner_html,
        context=" · ".join(context),
        tabs=tabs,
        q=html.escape(q, quote=True),
        sort_options=sort_options,
        hidden=hidden,
        clear=clear,
        rows="".join(rows) or (
             '<div class="empty"><h2>Nothing matches.</h2>'
             f'<p>no jobs match these filters — <a href="/?min={min_fit}">clear '
             'them</a></p></div>'
             if filtered else
             '<div class="empty"><h2>Let\'s get you set up.</h2>'
             '<p><a href="/welcome">Start the setup guide</a> — takes a couple '
             'of minutes</p></div>'
             if needs_setup else
             '<div class="empty"><h2>Quiet for now.</h2>'
             '<p>nothing matched yet — check <a href="/settings">your criteria</a> '
             'and wait for the next poll</p></div>'),
    )
    css = DASH_CSS + (billing_ui.BILLING_CSS if banner_html else "")
    return page("Jobs", body, css)
