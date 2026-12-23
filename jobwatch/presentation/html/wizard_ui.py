"""First-run setup wizard at /welcome: searches -> criteria -> resume, in
three linear steps. Reuses the same save endpoints as Settings (PUT
/api/profile, PUT /api/resume) — this page only assembles the payload and
lets the user leave at any point via the skip link. Reachable any time, not
just on first login; it pre-fills from the existing profile."""
from string import Template

from .onboarding_content import (ASSIST_CSS, ASSIST_JS, HELP_PANEL_HTML,
                                 INTERVIEW_QUESTIONS,
                                 RESUME_INTERVIEW_QUESTIONS, RESUME_TEMPLATES,
                                 SEARCH_HELP_HTML, SEARCH_INTERVIEW_QUESTIONS,
                                 SROW_CSS, SROW_HEAD_HTML,
                                 _js,
                                 advanced_details_html,
                                 assist_bar_html, assist_templates_js,
                                 interview_details_html, location_combobox_js,
                                 resume_templates_js, search_interview_html,
                                 template_select_html)
from ...container.config import TRIAL_DAYS
from .templates import NAV_CSS, esc, nav, page, subscribe_banner

WIZARD_CSS = NAV_CSS + SROW_CSS + ASSIST_CSS + """
.wizard{max-width:680px;margin:0 auto;padding:34px 24px 100px}
.wizard h1{font-size:28px;margin-bottom:6px}
.wstep-indicator{font-family:var(--mono);font-size:11.5px;letter-spacing:.14em;
  text-transform:uppercase;color:var(--acc);margin-bottom:26px}
.wstep{display:none}
.wstep.on{display:block;animation:rise .4s cubic-bezier(.22,1,.36,1) both}
.wstep h2{font-size:22px;margin-bottom:4px}
.wstep .lede{color:var(--muted);margin:0 0 24px;max-width:60ch}
.wblock{margin:20px 0}
.wnav{display:flex;align-items:center;gap:16px;margin-top:36px;
  padding-top:20px;border-top:1px solid var(--rule)}
.wnav .spacer{flex:1}
.wskip{font-family:var(--mono);font-size:11px;letter-spacing:.08em;
  text-transform:uppercase;color:var(--faint)}
.wskip:hover{color:var(--muted)}
.resumepaths{display:flex;flex-direction:column;gap:14px;margin:14px 0}
.opt{font-family:var(--mono);font-size:10px;letter-spacing:.12em;
  text-transform:uppercase;color:var(--faint);border:1px solid var(--rule);
  padding:2px 6px;margin-left:8px;vertical-align:middle}
"""

_PAGE = Template("""
$nav$banner
<div class="wizard">
  <h1>Let's set up your search</h1>
  <div class="wstep-indicator" id="step-indicator">Step 1 of 3</div>

  <!-- ================= STEP 1: SEARCHES ================= -->
  <section class="wstep on" data-step="1">
    <h2>What should we search for?</h2>
    <p class="lede">Not sure what to type, or how many results to ask for?
      Answer a few quick questions and we'll set up your searches — then
      tweak or add to them right below.</p>
    <div class="wblock">
      $search_interview
    </div>
    <div class="wblock">
      $searches_advanced
    </div>
  </section>

  <!-- ================= STEP 2: CRITERIA ================= -->
  <section class="wstep" data-step="2">
    <h2>What makes a job a good fit?</h2>
    <p class="lede">Answer a few questions and we'll draft this for you — or
      start from an example, or write it yourself.</p>
    <div class="wblock">
      $interview_criteria
    </div>
    <div class="wblock">
      $criteria_advanced
    </div>
  </section>

  <!-- ================= STEP 3: RESUME ================= -->
  <section class="wstep" data-step="3">
    <h2>Add your background (optional)</h2>
    <p class="lede">Start with your resume, then add anything a one-page version
      leaves out — projects, wins, context. It powers the "Tailor resume" and
      "Cover letter" buttons on job alerts: each one curates this down for a
      specific posting and sends back a PDF/DOCX, so the more you give it, the
      sharper the tailoring. Skip for now and add it later in Settings —
      nothing else depends on it.</p>
    <div class="resumepaths">
      <div class="uploadbox">
        <span class="k">Start from a file</span>
        <input type="file" id="resume-file" accept=".pdf,.docx">
        <button class="btn small" type="button" onclick="wizardUpload()" id="upload-btn">Convert to markdown</button>
        <span id="upload-status" class="hint" style="margin:0"></span>
      </div>
      $interview_resume
    </div>
    <div class="assistbar">
      $resume_template_select
    </div>
    <textarea id="wizard-resume" rows="12" spellcheck="false"
      placeholder="Paste your resume, then keep adding — projects, achievements, context. Markdown. Or leave blank and skip for now."></textarea>

    <label class="k acc" style="display:block;margin:22px 0 6px" for="cover_context">
      In your own words <span class="opt">optional</span></label>
    <p class="lede" style="margin:0 0 12px">Cover letters read this to sound like
      <em>you</em>, not a wordier resume. What pulls you toward this work, a
      homelab or side project that overlaps, the parts of a job you'd fight for.
      Skip it — you can always add it later in Settings.</p>
    <textarea id="cover_context" rows="6" spellcheck="true"
      placeholder="e.g. I run a homelab on a homestead and have spent more evenings than I'd admit on the exact problem this kind of company solves. The part I actually want is the platform side — deciding what the abstraction is, then making it boring enough nobody thinks about it again."></textarea>
  </section>

  <div class="wnav">
    <button class="btn" type="button" id="back-btn" onclick="prevStep()" style="visibility:hidden">Back</button>
    <span class="spacer"></span>
    <a class="wskip" href="/settings">I'll do this later — take me to settings</a>
    <button class="btn primary" type="button" id="next-btn" onclick="nextStep()">Next</button>
  </div>
</div>

<script>
const ASSIST_INITIAL = $data;
$assist_templates_js

function searchRow(s){
  const row = document.createElement('div');
  row.className = 'srow';
  row.innerHTML =
    '<input type="text" class="s-term" placeholder="search term">' +
    '<input type="text" class="s-loc" placeholder="location" autocomplete="off">' +
    '<label class="s-rem"><input type="checkbox" class="s-remote"> remote</label>' +
    '<input type="number" class="s-n" min="1" max="100" title="results wanted">' +
    '<input type="number" class="s-h" min="1" max="720" title="max posting age (hours)">' +
    '<button class="del" type="button" title="remove search">&#10005;</button>';
  row.querySelector('.s-term').value = s.search_term || '';
  row.querySelector('.s-loc').value = s.location || '';
  row.querySelector('.s-remote').checked = !!s.is_remote;
  row.querySelector('.s-n').value = s.results_wanted || 15;
  row.querySelector('.s-h').value = s.hours_old || 72;
  row.querySelector('.del').onclick = () => row.remove();
  return row;
}
function addSearch(){
  document.getElementById('searches')
    .appendChild(searchRow({location: 'United States', is_remote: true}));
}
const initialSearches = ASSIST_INITIAL.searches || [];
if (initialSearches.length){
  for (const s of initialSearches) document.getElementById('searches').appendChild(searchRow(s));
} else {
  addSearch();
}
document.getElementById('criteria').value = ASSIST_INITIAL.criteria || '';
document.getElementById('effort_prompt').value = ASSIST_INITIAL.effort_prompt || '';
document.getElementById('wizard-resume').value = ASSIST_INITIAL.resume_md || '';
document.getElementById('cover_context').value = ASSIST_INITIAL.cover_context || '';

let step = 1;
function showStep(n){
  step = n;
  document.querySelectorAll('.wstep').forEach(s =>
    s.classList.toggle('on', s.dataset.step == n));
  document.getElementById('step-indicator').textContent = 'Step ' + n + ' of 3';
  document.getElementById('back-btn').style.visibility = n === 1 ? 'hidden' : 'visible';
  document.getElementById('next-btn').textContent = n === 3 ? 'Start watching' : 'Next';
}
async function nextStep(){
  if (step === 1 && ![...document.querySelectorAll('.s-term')].some(i => i.value.trim())){
    alert('Add at least one search first.'); return;
  }
  if (step === 2 && !document.getElementById('criteria').value.trim()){
    alert('Add your fit criteria first — answer the questions above, start from an example, or write your own.');
    return;
  }
  if (step === 2 && !document.getElementById('effort_prompt').value.trim()){
    alert('Add the effort prompt too — answer the questions above, or write a line describing how to estimate workload.');
    return;
  }
  if (step === 2){
    const brackets = _bracketPlaceholders(document.getElementById('criteria').value);
    if (brackets.length && !confirm(
        'Your criteria still has placeholder text like ' + brackets[0] + '.\\n\\n' +
        "If that's a template you started from an example, replace every " +
        '[bracketed] spot with your own details first — left as-is, the ' +
        "scorer reads it literally and nothing will match, so you won't " +
        'get alerts.\\n\\nContinue anyway?')){
      return;
    }
  }
  if (step === 3){ finish(); return; }
  // A blocked save (e.g. more searches than the Free tier allows) opens the
  // upgrade gate and holds the user on this step rather than advancing past it.
  if (!(await saveProgress())) return;
  showStep(step + 1);
}
function prevStep(){ if (step > 1) showStep(step - 1); }

function _profilePayload(){
  return {
    notify_threshold: 70,
    criteria: document.getElementById('criteria').value,
    effort_prompt: document.getElementById('effort_prompt').value,
    tailor_resume: true,
    cover_letter: true,
    score_with_resume: false,
    cover_context: document.getElementById('cover_context').value,
    active: true,
    searches: [...document.querySelectorAll('.srow')].map(r => ({
      search_term: r.querySelector('.s-term').value.trim(),
      location: r.querySelector('.s-loc').value.trim(),
      is_remote: r.querySelector('.s-remote').checked,
      results_wanted: parseInt(r.querySelector('.s-n').value || '15', 10),
      hours_old: parseInt(r.querySelector('.s-h').value || '72', 10),
    })).filter(s => s.search_term),
  };
}

async function saveProgress(){
  try {
    const r = await fetch('/api/profile', {method:'PUT',
      headers:{'Content-Type':'application/json'}, body: JSON.stringify(_profilePayload())});
    // Tier-blocked save -> upgrade gate; caller stays on the current step.
    if (await assistGate(r)) return false;
  } catch(e){ /* network hiccup — advancing the wizard shouldn't block on this */ }
  return true;
}

async function wizardUpload(){
  const f = document.getElementById('resume-file').files[0];
  const status = document.getElementById('upload-status');
  if (!f){ status.textContent = 'choose a PDF or DOCX first'; status.className = 'hint err'; return; }
  const btn = document.getElementById('upload-btn');
  btn.disabled = true;
  status.textContent = 'converting — takes ~30s…'; status.className = 'hint';
  try {
    const fd = new FormData();
    fd.append('file', f);
    const r = await fetch('/api/resume/upload', {method:'POST', body: fd});
    if (r.ok){
      const data = await r.json();
      document.getElementById('wizard-resume').value = data.markdown;
      status.textContent = 'imported — review below. ' + (data.note || '');
      status.className = 'hint ok';
    } else { status.textContent = await r.text(); status.className = 'hint err'; }
  } catch(e){ status.textContent = 'upload failed: ' + e; status.className = 'hint err'; }
  btn.disabled = false;
}

async function finish(){
  const btn = document.getElementById('next-btn');
  btn.disabled = true; btn.textContent = 'Saving…';
  const payload = _profilePayload();
  try {
    const r = await fetch('/api/profile', {method:'PUT',
      headers:{'Content-Type':'application/json'}, body: JSON.stringify(payload)});
    if (await assistGate(r)){
      btn.disabled = false; btn.textContent = 'Start watching';
      return;
    }
    if (!r.ok){
      alert('save failed: ' + await r.text());
      btn.disabled = false; btn.textContent = 'Start watching';
      return;
    }
    const resumeText = document.getElementById('wizard-resume').value.trim();
    if (resumeText){
      await fetch('/api/resume', {method:'PUT',
        headers:{'Content-Type':'text/markdown'}, body: resumeText});
    }
    location.href = '/settings#notifications';
  } catch(e){
    alert('save failed: ' + e);
    btn.disabled = false; btn.textContent = 'Start watching';
  }
}

$assist_js
</script>
""")


def _trial_banner() -> str:
    """Post-signup nudge shown when the visitor came in via a 'start trial' CTA
    (the jw_intent cookie). Points at /pricing, where the Premium card runs the
    real Stripe Checkout for the trial."""
    return f"""
<div class="flash" style="max-width:1060px;margin:18px auto 0;display:flex;
  align-items:center;gap:14px;flex-wrap:wrap">
  <span>Welcome! Start your <b>{TRIAL_DAYS}-day Premium trial</b> — resume
    tailoring, cover letters, and the highest evaluation cap. Cancel anytime.</span>
  <a class="btn small primary" href="/pricing">Start {TRIAL_DAYS}-day trial</a>
</div>"""


def render_welcome(user: dict, profile: dict, resume_md: str,
                   show_subscribe_banner: bool = False,
                   trial_intent: bool = False) -> str:
    data = {
        "criteria": profile.get("criteria", ""),
        "effort_prompt": profile.get("effort_prompt", ""),
        "searches": profile.get("searches", []),
        "resume_md": resume_md,
        "cover_context": profile.get("cover_context", ""),
    }
    # Existing profiles (returning to /welcome, not a fresh signup) already
    # have real text worth showing — default Advanced open and the guided
    # questions collapsed for those; brand-new/empty profiles get the
    # opposite, so the questions are the first thing a new user sees.
    criteria_has_content = bool(profile.get("criteria", "").strip())
    searches_has_content = bool(profile.get("searches"))

    search_interview = search_interview_html(
        summary="Not sure? Answer a few questions and we'll set up your searches",
        prefix="ws", questions=SEARCH_INTERVIEW_QUESTIONS,
        endpoint="/api/searches/interview",
        status_id="ws-status", button_label="Suggest my searches",
        open_=not searches_has_content, advanced_id="ws-advanced")
    interview_criteria = interview_details_html(
        summary="Answer a few questions and we'll draft this for you",
        prefix="wc", questions=INTERVIEW_QUESTIONS,
        endpoint="/api/criteria/interview",
        targets={"criteria": "#criteria", "effort_prompt": "#effort_prompt"},
        status_id="wc-status", button_label="Draft my criteria",
        open_=not criteria_has_content, advanced_id="wc-advanced")
    interview_resume = interview_details_html(
        summary="No resume handy — or want to flesh it out? Answer a few questions",
        prefix="wr", questions=RESUME_INTERVIEW_QUESTIONS,
        endpoint="/api/resume/interview",
        targets={"markdown": "#wizard-resume"},
        status_id="wr-status", button_label="Draft my resume")
    assist_bar_criteria = assist_bar_html(
        status_id="wc-assist-status",
        improve_onclick="improveField('#criteria','/api/criteria/improve','criteria','wc-assist-status','criteria')",
        template_onchange="insertTemplate(this, {criteria:'#criteria', effort_prompt:'#effort_prompt'}, null, 'wc-assist-status')")
    resume_template_select = template_select_html(
        "insertTemplate(this, {markdown:'#wizard-resume'}, RESUME_TEMPLATES_DATA)",
        templates=RESUME_TEMPLATES,
        placeholder="Or insert an example resume…")

    searches_advanced = advanced_details_html(
        summary="Advanced: edit your searches directly",
        id_="ws-advanced", open_=searches_has_content,
        body=f"""{SROW_HEAD_HTML}
          <div id="searches"></div>
          <button class="add" type="button" onclick="addSearch()">+ add search</button>
          <p class="hint">Each row is one job-board query per poll. Keep terms broad —
            the AI scorer does the real filtering.</p>
          {SEARCH_HELP_HTML}""")
    criteria_advanced = advanced_details_html(
        summary="Advanced: write your own criteria",
        id_="wc-advanced", open_=criteria_has_content,
        body=f"""{assist_bar_criteria}
          <textarea id="criteria" rows="14" spellcheck="false"
            placeholder="{esc(_short_placeholder())}"></textarea>
          {HELP_PANEL_HTML}
          <div style="margin-top:18px">
            <span class="k acc">Effort prompt</span>
            <textarea id="effort_prompt" rows="4" spellcheck="false"
              placeholder="{esc("e.g. Estimate hours/week and pace for a candidate with N years of experience.")}"></textarea>
            <p class="hint">How the model should estimate workload/lifestyle per
              posting. Filled in automatically by the questions above, or write
              your own.</p>
          </div>""")

    if trial_intent:
        banner = _trial_banner()
    elif show_subscribe_banner:
        banner = subscribe_banner(
            "You're on the Free plan. Upgrade to Premium to unlock resume "
            "tailoring and cover letters.")
    else:
        banner = ""
    body = _PAGE.safe_substitute(
        nav=nav(user, "welcome"),
        banner=banner,
        data=_js(data),
        assist_templates_js=assist_templates_js() + resume_templates_js(),
        assist_js=ASSIST_JS + location_combobox_js(),
        interview_criteria=interview_criteria,
        interview_resume=interview_resume,
        criteria_advanced=criteria_advanced,
        searches_advanced=searches_advanced,
        resume_template_select=resume_template_select,
        search_interview=search_interview,
    )
    return page("Welcome", body, WIZARD_CSS)


def _short_placeholder() -> str:
    return "Who you are, your hard requirements, preferences, and dealbreakers…"
