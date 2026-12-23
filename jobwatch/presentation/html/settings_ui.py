"""Settings page: Criteria / Resume / Notifications / Account, left-rail nav.
One server-rendered page; JS toggles sections via location.hash."""
import json
from string import Template

from .onboarding_content import (ASSIST_CSS, ASSIST_JS, HELP_PANEL_HTML,
                                 INTERVIEW_QUESTIONS, PLACEHOLDER_CRITERIA,
                                 PLACEHOLDER_EFFORT, RESUME_INTERVIEW_QUESTIONS,
                                 RESUME_TEMPLATES, SEARCH_HELP_HTML,
                                 SEARCH_INTERVIEW_QUESTIONS, SROW_CSS,
                                 SROW_HEAD_HTML,
                                 advanced_details_html,
                                 assist_bar_html, assist_templates_js,
                                 interview_details_html, location_combobox_js,
                                 resume_templates_js, search_interview_html)
from . import billing_ui
from .templates import NAV_CSS, esc, nav, page

SETTINGS_CSS = NAV_CSS + SROW_CSS + ASSIST_CSS + """
.settings{display:grid;grid-template-columns:180px 1fr;gap:40px;max-width:1060px;
  margin:0 auto;padding:34px 24px 90px}
@media (max-width:760px){.settings{grid-template-columns:1fr;gap:16px}}
.rail{display:flex;flex-direction:column;gap:4px;align-self:start;position:sticky;top:24px}
@media (max-width:760px){.rail{flex-direction:row;flex-wrap:wrap;position:static}}
.rail a{font-family:var(--mono);font-size:11.5px;letter-spacing:.14em;
  text-transform:uppercase;color:var(--muted);padding:9px 12px;
  border-left:2px solid transparent}
.rail a:hover{color:var(--text);text-decoration:none}
.rail a.on{color:var(--acc);border-left-color:var(--acc)}
section.tab{display:none}
section.tab.on{display:block;animation:rise .4s cubic-bezier(.22,1,.36,1) both}
section.tab>h2{font-size:26px;margin-bottom:4px}
section.tab>.lede{color:var(--muted);margin:0 0 28px;max-width:60ch}
.block{border-top:1px solid var(--rule);padding:22px 0 8px;margin-top:8px}
.block>.k{display:block;margin-bottom:12px}
.opt{font-family:var(--mono);font-size:10px;letter-spacing:.12em;
  text-transform:uppercase;color:var(--faint);border:1px solid var(--rule);
  padding:2px 6px;margin-left:8px;vertical-align:middle}
.hint{color:var(--faint);font-size:13px;margin:8px 0 0}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:0 28px}
@media (max-width:640px){.grid2{grid-template-columns:1fr}}
.check{display:flex;align-items:center;gap:10px;margin:14px 0;cursor:pointer;font-size:14.5px}
.savebar{position:sticky;bottom:0;display:flex;align-items:center;gap:16px;
  padding:14px 0;background:linear-gradient(transparent,var(--bg) 30%);z-index:5}
#save-status{font-family:var(--mono);font-size:12px;color:var(--muted)}
#save-status.ok{color:var(--ok)}#save-status.err{color:var(--danger)}

/* notifications setup */
.steps{counter-reset:step;list-style:none;margin:0;padding:0}
.steps li{counter-increment:step;position:relative;padding:0 0 26px 56px}
.steps li::before{content:counter(step);position:absolute;left:0;top:-2px;
  font-family:var(--serif);font-style:italic;font-weight:600;font-size:26px;
  color:var(--acc);width:38px;text-align:center}
.steps li::after{content:'';position:absolute;left:19px;top:34px;bottom:6px;
  width:1px;background:var(--rule)}
.steps li:last-child::after{display:none}
.copyrow{display:flex;align-items:center;gap:10px;margin:10px 0;
  background:var(--surface);border:1px solid var(--rule);padding:10px 14px}
.copyrow code{font-family:var(--mono);font-size:13px;color:var(--text);
  flex:1;overflow-wrap:anywhere}
.copyrow button{background:none;border:1px solid var(--rule-strong);
  color:var(--muted);cursor:pointer;font-family:var(--mono);font-size:10.5px;
  letter-spacing:.1em;text-transform:uppercase;padding:6px 10px;white-space:nowrap}
.copyrow button:hover{border-color:var(--acc);color:var(--acc)}
.applinks{display:flex;gap:14px;margin:10px 0;flex-wrap:wrap}

/* resume tab */
#editor{margin-top:14px}
.toastui-editor-defaultUI{border-color:var(--rule)!important;max-width:100%}
/* let the toolbar wrap instead of forcing the whole page wider than a phone */
.toastui-editor-defaultUI-toolbar{flex-wrap:wrap!important;height:auto!important}
.toastui-editor-toolbar{height:auto!important}
.toastui-editor-dark .toastui-editor-defaultUI-toolbar{background:var(--surface)!important;
  border-color:var(--rule)!important}
.toastui-editor-dark .toastui-editor-md-container,
.toastui-editor-dark .toastui-editor-ww-container{background:var(--surface)!important}
.uploadbox{border:1px dashed var(--rule-strong);padding:18px;margin:14px 0;
  display:flex;align-items:center;gap:16px;flex-wrap:wrap}
.uploadbox input[type=file]{color:var(--muted);font-family:var(--mono);font-size:12px}

/* usage tab */
.qbar{display:grid;grid-template-columns:130px 1fr 90px;align-items:center;
  gap:12px;margin:14px 0}
.qbar .k{margin:0}
.qbar .track{height:8px;background:var(--rule);position:relative}
.qbar .fill{height:100%;background:var(--acc)}
.qbar .fill.full{background:var(--danger)}
.qbar .n{font-family:var(--mono);font-size:12px;color:var(--muted);text-align:right}
"""

_PAGE = Template("""
$nav
<div class="settings">
  <nav class="rail">
    <a href="#criteria" data-tab="criteria">Criteria</a>
    <a href="#resume" data-tab="resume">Background</a>
    <a href="#notifications" data-tab="notifications">Notifications</a>
    <a href="#usage" data-tab="usage">Usage</a>
    <a href="#account" data-tab="account">Account</a>$billing_rail
  </nav>
  <div>

  <!-- ================= CRITERIA ================= -->
  <section class="tab" id="tab-criteria">
    <h2>Search criteria</h2>
    <p class="lede">What to search for and how the scorer should judge fit.
      Changes apply on the next poll cycle.</p>

    <div class="block">
      <span class="k acc">Searches</span>
      $search_interview
      $searches_advanced
    </div>

    <div class="block">
      <span class="k acc">Fit criteria</span>
      $interview_criteria
      $criteria_advanced
      <label class="check"><input type="checkbox" id="score_with_resume">
        Also score against my resume — jobs matching my experience rank higher</label>
      <p class="hint">Sends your saved resume along with the criteria on every
        scoring call. Hard requirements in the criteria still win; the resume
        refines the score within them.</p>
    </div>

    <div class="block">
      <span class="k acc">Alerts</span>
      <div class="grid2">
        <label class="field"><span class="k">Notify threshold (fit %)</span>
          <input type="number" id="notify_threshold" min="0" max="100"></label>
      </div>
      <label class="check"><input type="checkbox" id="tailor_resume">
        Enable the "Tailor resume" button on notifications</label>
      <label class="check"><input type="checkbox" id="cover_letter">
        Enable the "Cover letter" button on notifications</label>
      <p class="hint">These buttons appear on each job alert (and on the
        dashboard). "Tailor resume" rewrites your saved resume for that
        specific posting; "Cover letter" drafts a letter from it. Both send
        back a PDF/DOCX, so they need a resume saved in the Background tab —
        where you can also set the voice cover letters write in.</p>
      <label class="field"><span class="k">Max resume pages</span>
        <input type="number" id="max_resume_pages" min="1" max="3"></label>
      <label class="check"><input type="checkbox" id="active">
        Include my searches in the poll cycle</label>
    </div>

    <div class="savebar">
      <button class="btn primary" onclick="saveProfile()">Save criteria</button>
      <span id="save-status"></span>
    </div>
  </section>

  <!-- ================= RESUME ================= -->
  <section class="tab" id="tab-resume">
    <h2>Your background</h2>
    <p class="lede">Start with your resume, then keep adding — projects that never
      fit on one page, numbers you're proud of, the context a bullet point
      flattens. This is the raw material the tailoring step draws from, so
      overstuff it: it only ever gets trimmed to fit a job, never padded with
      things you didn't write. Markdown, up to 60,000 characters.</p>

    <div class="uploadbox">
      <span class="k">Start from a file</span>
      <input type="file" id="resume-file" accept=".pdf,.docx">
      <button class="btn small" onclick="uploadResume()" id="upload-btn">Convert to markdown</button>
      <span id="upload-status" class="hint" style="margin:0"></span>
    </div>
    <p class="hint">PDF or DOCX. An LLM converts it to Markdown and loads it into
      the editor below — review it, then add anything the resume leaves out
      before you Save. Nothing is stored until you save.</p>

    $interview_resume
    $assist_bar_resume

    <div id="editor"></div>
    <div class="savebar">
      <button class="btn primary" onclick="saveResume()">Save resume</button>
      <span id="resume-status" class="hint" style="margin:0"></span>
    </div>

    <div class="block">
      <span class="k acc">Cover-letter voice <span class="opt">optional</span></span>
      <p class="hint">Your resume lists what you did. This is where you say it in
        your own words — the raw material a cover letter uses to sound like
        <em>you</em> instead of a wordier resume. Write like you'd talk: what
        pulls you toward this kind of work, a homelab or side project or hobby
        that overlaps, why you're looking, the parts of a job you'd fight for.
        Only cover letters read this — never scoring, never shared. Facts still
        come only from here and your resume; nothing is invented.</p>
      <textarea id="cover_context" rows="7" spellcheck="true"
        placeholder="e.g. I run a homelab on a homestead — Unraid, a rack of Docker services, the usual pile of things I want to reach from my phone. I've spent more evenings than I'd admit on the exact problem this company solves. The part of the job I actually want is the platform side: deciding what the abstraction is, then making it boring enough that nobody has to think about it again."></textarea>
      <div class="savebar">
        <button class="btn primary" onclick="saveProfile('cover-save-hint')">Save voice</button>
        <span id="cover-save-hint" class="hint" style="margin:0"></span>
      </div>
    </div>
  </section>

  <!-- ================= NOTIFICATIONS ================= -->
  <section class="tab" id="tab-notifications">
    <h2>Notifications</h2>
    <p class="lede">Job alerts arrive as push notifications via ntfy —
      a free, open-source push service this server hosts itself.</p>

    <ol class="steps">
      <li>
        <span class="k acc">Install the ntfy app</span>
        <div class="applinks">
          <a class="btn small" href="https://play.google.com/store/apps/details?id=io.heckel.ntfy" target="_blank" rel="noopener">Android</a>
          <a class="btn small" href="https://apps.apple.com/us/app/ntfy/id1625396347" target="_blank" rel="noopener">iPhone</a>
        </div>
      </li>
      <li>
        <span class="k acc">Point it at our server</span>
        <p class="hint">In the app: <b>+ Subscribe to topic → Use another server</b>,
          then paste this server URL:</p>
        <div class="copyrow"><code id="cp-server">$ntfy_url</code>
          <button onclick="copyText('cp-server', this)">Copy</button></div>
      </li>
      <li>
        <span class="k acc">Subscribe to your private topic</span>
        <p class="hint">Your topic is a secret — anyone who has it can read your
          job alerts. Don't share it.</p>
        <div class="copyrow"><code id="cp-topic">$topic</code>
          <button onclick="copyText('cp-topic', this)">Copy</button></div>
        <p class="hint">No username or password needed — reading needs only the topic.</p>
      </li>
      <li>
        <span class="k acc">Test it</span>
        <div class="applinks">
          <button class="btn small" onclick="ntfyTest(this)">Send test notification</button>
        </div>
        <p class="hint">$ntfy_verified_line</p>
      </li>
    </ol>

    <div class="block">
      <span class="k acc">Daily email digest</span>
      <p class="hint">Once a day, Hired Watch can email you the new matches above
        your notify threshold. Saved with the Save button below.</p>
      <label class="field"><span class="k">Digest mode</span>
        <select id="email_digest">
          <option value="auto">Auto — email me daily only if ntfy isn't set up</option>
          <option value="on">On — always send the daily digest</option>
          <option value="off">Off — never email me matches</option>
        </select></label>
      <div class="savebar">
        <button class="btn primary" onclick="saveProfile('digest-save-hint')">Save</button>
        <span id="digest-save-hint" class="hint" style="margin:0"></span>
      </div>
    </div>

    <div class="block">
      <span class="k acc">Regenerate topic</span>
      <p class="hint">If your topic leaks, generate a new one. Every device must
        re-subscribe to the new topic afterwards.</p>
      <div class="applinks">
        <button class="btn small danger" onclick="regenTopic(this)">Regenerate topic</button>
      </div>
    </div>
  </section>$usage_section

  <!-- ================= ACCOUNT ================= -->
  <section class="tab" id="tab-account">
    <h2>Account</h2>
    <p class="lede">$email</p>

    <div class="block">
      <span class="k acc">Change password</span>
      <div class="grid2">
        <label class="field"><span class="k">Current password</span>
          <input type="password" id="pw-current" autocomplete="current-password"></label>
        <label class="field"><span class="k">New password (10+ characters)</span>
          <input type="password" id="pw-new" minlength="10" autocomplete="new-password"></label>
      </div>
      <div class="applinks">
        <button class="btn" onclick="changePassword(this)">Update password</button>
        <span id="pw-status" class="hint" style="margin:0"></span>
      </div>
      <p class="hint">Changing your password signs out all other sessions.</p>
    </div>

    <div class="block">
      <span class="k acc">Notification button token</span>
      <p class="hint">The action buttons inside notifications carry a limited
        token (it can only trigger tailoring and fetch PDFs). If a phone with
        old notifications is lost, regenerate it — old buttons stop working.</p>
      <div class="applinks">
        <button class="btn small danger" onclick="regenActionToken(this)">Regenerate token</button>
      </div>
    </div>

    <div class="block">
      <span class="k acc">Export your data</span>
      <p class="hint">Download a zip with your profile, resume, criteria,
        job history, tailor history, and every tailored document as a file
        (<code>data.json</code> plus the PDFs/DOCXs). Limited to 2 exports
        per day.</p>
      <div class="applinks">
        <a class="btn small" href="/api/account/export">Download export</a>
      </div>
    </div>

    <div class="block">
      <span class="k acc" style="color:var(--danger)">Danger zone</span>
      <p class="hint">Deleting your account is permanent: your profile,
        resume, criteria, job history, tailored documents, and subscription
        are all removed immediately and cannot be recovered. Export your
        data first if you want a copy.</p>
      <label class="field"><span class="k">Password</span>
        <input type="password" id="del-password" autocomplete="current-password"></label>
      <label class="field"><span class="k">Type DELETE to confirm</span>
        <input type="text" id="del-confirm" autocomplete="off"></label>
      <div class="applinks">
        <button class="btn small danger" onclick="deleteAccount(this)">Delete account</button>
        <span id="del-status" class="hint" style="margin:0"></span>
      </div>
    </div>
  </section>$billing_section

  </div>
</div>

<link rel="stylesheet" href="/static/toastui/toastui-editor.min.css">
<link rel="stylesheet" href="/static/toastui/toastui-editor-dark.min.css">
<script src="/static/toastui/toastui-editor-all.min.js"></script>
<script>
const initial = $data;

/* ---- tabs ---- */
function showTab(name){
  document.querySelectorAll('section.tab').forEach(s =>
    s.classList.toggle('on', s.id === 'tab-' + name));
  document.querySelectorAll('.rail a').forEach(a =>
    a.classList.toggle('on', a.dataset.tab === name));
}
function syncTab(){
  const h = location.hash.replace('#','');
  showTab($tab_list.includes(h) ? h : 'criteria');
}
window.addEventListener('hashchange', syncTab);
syncTab();

/* ---- criteria form ---- */
let dirty = false;
function markDirty(){ dirty = true; setStatus('save-status', 'unsaved changes', ''); }
window.addEventListener('beforeunload', e => { if (dirty) e.preventDefault(); });
function setStatus(id, msg, cls){
  const el = document.getElementById(id);
  el.textContent = msg; el.className = cls || 'hint';
  if (id === 'save-status'){
    el.className = cls;
    // the digest block (Notifications tab) has its own Save button but
    // shares the one profile save flow — mirror the status there too
    const mirror = document.getElementById('digest-save-hint');
    if (mirror) mirror.textContent = msg;
  }
}

function searchRow(s){
  const row = document.createElement('div');
  row.className = 'srow';
  row.innerHTML =
    '<input type="text" class="s-term" placeholder="search term">' +
    '<input type="text" class="s-loc" placeholder="location" autocomplete="off">' +
    '<label class="s-rem"><input type="checkbox" class="s-remote"> remote</label>' +
    '<input type="number" class="s-n" min="1" max="100" title="results wanted">' +
    '<input type="number" class="s-h" min="1" max="720" title="max posting age (hours)">' +
    '<button class="del" title="remove search">&#10005;</button>';
  row.querySelector('.s-term').value = s.search_term || '';
  row.querySelector('.s-loc').value = s.location || '';
  row.querySelector('.s-remote').checked = !!s.is_remote;
  row.querySelector('.s-n').value = s.results_wanted || 15;
  row.querySelector('.s-h').value = s.hours_old || 72;
  row.querySelector('.del').onclick = () => { row.remove(); markDirty(); };
  row.querySelectorAll('input').forEach(i => i.addEventListener('input', markDirty));
  return row;
}
function addSearch(){
  document.getElementById('searches')
    .appendChild(searchRow({location: 'United States', is_remote: true}));
  markDirty();
}
for (const s of (initial.searches || []))
  document.getElementById('searches').appendChild(searchRow(s));

for (const id of ['criteria','effort_prompt','notify_threshold','max_resume_pages','cover_context']){
  const el = document.getElementById(id);
  el.value = initial[id] == null ? '' : initial[id];
  el.addEventListener('input', markDirty);
}
for (const id of ['tailor_resume','cover_letter','score_with_resume','active']){
  const el = document.getElementById(id);
  el.checked = !!initial[id];
  el.addEventListener('change', markDirty);
}
// tri-state daily digest: null = auto, 1/true = on, 0/false = off
const digestSel = document.getElementById('email_digest');
digestSel.value = initial.email_digest == null ? 'auto'
  : (initial.email_digest ? 'on' : 'off');
digestSel.addEventListener('change', markDirty);

async function saveProfile(statusEl='save-status'){
  const brackets = _bracketPlaceholders(document.getElementById('criteria').value);
  if (brackets.length && !confirm(
      'Your criteria still has placeholder text like ' + brackets[0] + '.\\n\\n' +
      "If that's a template you started from an example, replace every " +
      '[bracketed] spot with your own details first — left as-is, the ' +
      "scorer reads it literally and nothing will match, so you won't " +
      'get alerts.\\n\\nSave anyway?')){
    setStatus(statusEl, 'not saved — replace the [bracketed] placeholders first', 'err');
    return;
  }
  setStatus(statusEl, 'saving…', '');
  const payload = {
    notify_threshold: parseInt(document.getElementById('notify_threshold').value || '70', 10),
    criteria: document.getElementById('criteria').value,
    effort_prompt: document.getElementById('effort_prompt').value,
    tailor_resume: document.getElementById('tailor_resume').checked,
    cover_letter: document.getElementById('cover_letter').checked,
    score_with_resume: document.getElementById('score_with_resume').checked,
    max_resume_pages: parseInt(document.getElementById('max_resume_pages').value || '1', 10),
    cover_context: document.getElementById('cover_context').value,
    email_digest: digestSel.value === 'auto' ? null : digestSel.value === 'on',
    active: document.getElementById('active').checked,
    searches: [...document.querySelectorAll('.srow')].map(r => ({
      search_term: r.querySelector('.s-term').value.trim(),
      location: r.querySelector('.s-loc').value.trim(),
      is_remote: r.querySelector('.s-remote').checked,
      results_wanted: parseInt(r.querySelector('.s-n').value || '15', 10),
      hours_old: parseInt(r.querySelector('.s-h').value || '72', 10),
    })).filter(s => s.search_term),
  };
  try {
    const r = await fetch('/api/profile', {method:'PUT',
      headers:{'Content-Type':'application/json'}, body: JSON.stringify(payload)});
    if (r.ok){ dirty = false; setStatus(statusEl, 'saved ✓ — applies next poll', 'ok'); }
    else setStatus(statusEl, 'save failed: ' + await r.text(), 'err');
  } catch(e){ setStatus(statusEl, 'save failed: ' + e, 'err'); }
}

/* ---- resume editor ---- */
const editor = new toastui.Editor({
  el: document.getElementById('editor'),
  height: '540px',
  initialEditType: 'wysiwyg',
  usageStatistics: false,
  theme: 'dark',
  initialValue: initial.resume_md || '',
});
editor.on('change', () => setStatus('resume-status', 'unsaved changes', ''));

async function saveResume(){
  setStatus('resume-status', 'saving…', '');
  try {
    const r = await fetch('/api/resume', {method:'PUT',
      headers:{'Content-Type':'text/markdown'}, body: editor.getMarkdown()});
    if (r.ok) setStatus('resume-status', 'saved ✓', 'ok');
    else setStatus('resume-status', 'save failed: ' + await r.text(), 'err');
  } catch(e){ setStatus('resume-status', 'save failed: ' + e, 'err'); }
}

async function uploadResume(){
  const f = document.getElementById('resume-file').files[0];
  if (!f){ setStatus('upload-status', 'choose a PDF or DOCX first', 'err'); return; }
  const btn = document.getElementById('upload-btn');
  btn.disabled = true;
  setStatus('upload-status', 'converting — takes ~30s…', '');
  try {
    const fd = new FormData();
    fd.append('file', f);
    const r = await fetch('/api/resume/upload', {method:'POST', body: fd});
    if (r.ok){
      const data = await r.json();
      editor.setMarkdown(data.markdown);
      setStatus('upload-status',
        'imported — review below, then Save. ' + (data.note || ''), 'ok');
    } else setStatus('upload-status', await r.text(), 'err');
  } catch(e){ setStatus('upload-status', 'upload failed: ' + e, 'err'); }
  btn.disabled = false;
}

/* ---- notifications ---- */
function copyText(id, btn){
  navigator.clipboard.writeText(document.getElementById(id).textContent)
    .then(() => { btn.textContent = 'Copied'; setTimeout(() => btn.textContent = 'Copy', 1500); });
}
async function ntfyTest(btn){
  btn.disabled = true; btn.textContent = 'Sending…';
  const r = await fetch('/api/ntfy/test', {method:'POST'});
  btn.textContent = r.ok ? 'Sent — check your phone' : 'Failed: ' + await r.text();
  setTimeout(() => { btn.disabled = false; btn.textContent = 'Send test notification'; }, 4000);
}
async function regenTopic(btn){
  if (!confirm('Generate a new topic? Every device must re-subscribe.')) return;
  const r = await fetch('/api/ntfy/regenerate-topic', {method:'POST'});
  if (r.ok){ const d = await r.json();
    document.getElementById('cp-topic').textContent = d.topic;
    btn.textContent = 'Topic regenerated';
  } else btn.textContent = 'Failed';
}
async function regenActionToken(btn){
  if (!confirm('Regenerate? Buttons on already-delivered notifications stop working.')) return;
  const r = await fetch('/api/action-token/regenerate', {method:'POST'});
  btn.textContent = r.ok ? 'Regenerated' : 'Failed';
}

/* ---- account ---- */
async function changePassword(btn){
  const cur = document.getElementById('pw-current').value;
  const nw = document.getElementById('pw-new').value;
  if (nw.length < 10){ setStatus('pw-status', 'new password too short', 'err'); return; }
  btn.disabled = true;
  const r = await fetch('/api/account/password', {method:'POST',
    headers:{'Content-Type':'application/json'},
    body: JSON.stringify({current: cur, new: nw})});
  setStatus('pw-status', r.ok ? 'password updated ✓' : await r.text(), r.ok ? 'ok' : 'err');
  btn.disabled = false;
}

async function deleteAccount(btn){
  const confirmText = document.getElementById('del-confirm').value;
  if (confirmText !== 'DELETE'){
    setStatus('del-status', 'type DELETE (all caps) to confirm', 'err');
    return;
  }
  const password = document.getElementById('del-password').value;
  if (!password){
    setStatus('del-status', 'enter your password', 'err');
    return;
  }
  if (!confirm('This permanently deletes your account and all data. Continue?')) return;
  btn.disabled = true;
  setStatus('del-status', 'deleting…', '');
  try {
    const r = await fetch('/api/account/delete', {method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({password})});
    if (r.ok){ location.href = '/login'; return; }
    setStatus('del-status', await r.text(), 'err');
  } catch(e){ setStatus('del-status', 'failed: ' + e, 'err'); }
  btn.disabled = false;
}

document.addEventListener('keydown', e => {
  if ((e.metaKey || e.ctrlKey) && e.key === 's'){
    e.preventDefault();
    if (document.getElementById('tab-resume').classList.contains('on')) saveResume();
    else saveProfile();
  }
});

$assist_templates_js
$assist_js
</script>
""")


def _js(value) -> str:
    # <\/ so markdown containing "</script>" can't break out of the script tag
    return json.dumps(value).replace("</", "<\\/")


# The monthly tool quotas (evaluations shown separately). "tailor" is the
# shared tailored-resume + cover-letter budget.
_USAGE_KIND_ORDER = ("tailor", "improve", "onboard", "upload")
_USAGE_KIND_LABELS = {
    "tailor": "Tailored resumes & cover letters",
    "improve": "Improve With AI",
    "onboard": "Setup drafts",
    "upload": "Resume imports",
}
_TIER_LABELS = {"free": "Free", "basic": "Basic", "premium": "Premium"}


def _usage_section_html(usage: dict) -> str:
    """The "Usage" tab — always rendered (dashboard_routes._usage_view
    always builds this dict, unlike billing's None-when-off dict): quota
    bars exist in household deployments too, since GetEntitlement's
    billing-disabled branch still hands back real limits_active numbers.

    `usage` is dataclasses.asdict(GetUsageSummary result) plus a
    "fallback_daily_limit" key the route appends (container.config value,
    not part of the per-user Dto) — see dashboard_routes.py's _usage_view.
    """
    def _bar(label: str, used: int, limit: int, used_fmt: str = "") -> str:
        pct = 100 if limit <= 0 else min(100, round(100 * used / limit))
        full_cls = " full" if limit <= 0 or used >= limit else ""
        n = used_fmt or f"{used} / {limit}"
        return f"""
      <div class="qbar">
        <span class="k">{esc(label)}</span>
        <div class="track"><div class="fill{full_cls}" style="width:{pct}%"></div></div>
        <span class="n">{n}</span>
      </div>"""

    ev = usage.get("evaluations") or {"used_this_month": 0, "limit": 0}
    ev_used, ev_limit = ev["used_this_month"], ev["limit"]
    tier_label = _TIER_LABELS.get(usage.get("tier", "free"), "Free")
    eval_bar = _bar("Evaluations this month", ev_used, ev_limit,
                    used_fmt=f"{ev_used:,} / {ev_limit:,}")

    bars = []
    for kind in _USAGE_KIND_ORDER:
        q = usage["usage"].get(kind) or {"used_this_month": 0, "limit": 0}
        used, limit = q["used_this_month"], q["limit"]
        # limit==0 (feature not on this tier — e.g. Free/Basic have no
        # tailoring or Improve-With-AI) reads as "not included": bar shows full.
        bars.append(_bar(_USAGE_KIND_LABELS[kind], used, limit))

    # Month-to-date spend is intentionally NOT surfaced to the user: seeing a
    # running dollar total against their cap makes some users feel they're not
    # getting their money's worth. Quotas communicate the limits that actually
    # matter without putting a price on their usage. The operator-facing spend
    # view stays in admin_ui.
    fallback_limit = usage.get("fallback_daily_limit", 0)
    return f"""
  <section class="tab" id="tab-usage">
    <h2>Usage</h2>
    <p class="lede">You're on the <b>{esc(tier_label)}</b> plan.</p>

    <div class="block">
      <span class="k acc">Evaluations</span>
      {eval_bar}
      <p class="hint">Your monthly evaluation cap — one per job scored against
        your criteria. Resets on the 1st of each month (UTC).</p>
    </div>
    <div class="block">
      <span class="k acc">Tools · this month</span>
      {''.join(bars)}
      <p class="hint">Tailored resumes and cover letters share one monthly
        budget. Improve With AI is Premium-only (0 shown means not included on
        your plan). Setup drafts and resume imports are available on every plan.
        All reset on the 1st (UTC).</p>
    </div>
    <div class="block">
      <span class="k acc">What happens at the cap</span>
      <p class="hint">Job scoring pauses once you hit your monthly evaluation
        cap (or your monthly OpenRouter credit), and resumes automatically on
        the 1st. The AI tools fall back to a lower-cost budget model — capped
        at {fallback_limit} generations per day — once your monthly credit is
        hit.</p>
    </div>
  </section>"""


def _billing_section_html(billing: dict) -> str:
    """The "Billing" tab — only rendered when render_settings gets a
    non-None `billing` dict (i.e. container.config.BILLING_ENABLED), so a
    household deployment never sees this markup at all.

    Shows the three tier cards with the user's current tier marked and the
    right CTA per card (subscribe / switch / cancel) — all driven on-site via
    the billing JS, no Stripe-hosted portal. The shared billing JS
    (billing_ui.checkout_js) is included once."""
    # Returned from a completed Stripe Checkout (?upgraded=1) — one-shot flash.
    flash = billing_ui.upgraded_flash() if billing.get("just_upgraded") else ""

    # The hero: plan name + status chip + billed price / renewal date.
    hero = billing_ui.billing_status_panel(
        tier=billing.get("tier", "free"),
        plan=billing.get("plan", "none"),
        trial_ends_at=billing.get("trial_ends_at"),
        current_period_end=billing.get("current_period_end"))

    # A scheduled (deferred) plan change shows as a notice with the current
    # plan, the pending plan, when it starts, what they'll be billed, and a
    # "Keep current plan" revert button.
    notice = ""
    if billing.get("pending_tier"):
        notice = billing_ui.pending_change_notice(
            current_tier=billing.get("tier", "free"),
            pending_tier=billing["pending_tier"],
            effective_at=billing.get("pending_effective_at"))

    beta = billing.get("beta", False)
    banner = billing_ui.beta_banner(beta)
    cards = billing_ui.tier_cards(
        current_tier=billing.get("tier", "free"),
        has_subscription=billing.get("has_subscription", False),
        beta=beta)
    # During beta every plan is unlocked, so there's nothing to change — a
    # pending-change notice would be stale, and the CTAs are blocked anyway.
    change_label = "Plans" if beta else "Change plan"
    return f"""
  <section class="tab" id="tab-billing">
    <h2>Billing</h2>
    {flash}
    {banner}
    {hero}
    {"" if beta else notice}
    <div class="bill-change">
      <span class="k acc">{change_label}</span>
      {cards}
    </div>
  </section>
  {billing_ui.checkout_js()}"""


def render_settings(user: dict, profile: dict, resume_md: str,
                    ntfy_public_url: str, usage: dict,
                    billing: dict | None = None) -> str:
    data = {
        "criteria": profile.get("criteria", ""),
        "effort_prompt": profile.get("effort_prompt", ""),
        "notify_threshold": profile.get("notify_threshold", 70),
        "tailor_resume": bool(profile.get("tailor_resume")),
        "cover_letter": bool(profile.get("cover_letter")),
        "score_with_resume": bool(profile.get("score_with_resume")),
        "max_resume_pages": profile.get("max_resume_pages", 1),
        # tri-state: None = auto, 1 = on, 0 = off (see the digest select's
        # init JS above) — must stay null/1/0, not coerced to bool.
        "email_digest": profile.get("email_digest"),
        "active": bool(profile.get("active")),
        "searches": profile.get("searches", []),
        "resume_md": resume_md,
        "cover_context": profile.get("cover_context", ""),
    }
    verified_at = profile.get("ntfy_verified_at")
    ntfy_verified_line = (
        f"Test notification last confirmed {esc(verified_at)} UTC."
        if verified_at else
        "Test notification never confirmed — in Auto mode the daily email "
        "digest stays on until one succeeds.")
    # Existing accounts land here with real saved criteria/searches most of
    # the time — default Advanced open (their real text visible) and the
    # guided questions collapsed for those; an account that cleared its
    # criteria gets the opposite, so the questions are what it sees first.
    criteria_has_content = bool(profile.get("criteria", "").strip())
    searches_has_content = bool(profile.get("searches"))

    search_interview = search_interview_html(
        summary="Not sure what to search? Answer a few questions and we'll set it up",
        prefix="ss", questions=SEARCH_INTERVIEW_QUESTIONS,
        endpoint="/api/searches/interview",
        status_id="ss-status", button_label="Suggest my searches",
        open_=not searches_has_content, advanced_id="ss-advanced")
    interview_criteria = interview_details_html(
        summary="Prefer questions? Answer a few and let AI draft this",
        prefix="s", questions=INTERVIEW_QUESTIONS,
        endpoint="/api/criteria/interview",
        targets={"criteria": "#criteria", "effort_prompt": "#effort_prompt"},
        status_id="s-crit-status", button_label="Draft my criteria",
        open_=not criteria_has_content, advanced_id="s-crit-advanced")
    assist_bar_criteria = assist_bar_html(
        status_id="s-crit-assist-status",
        improve_onclick="improveField('#criteria','/api/criteria/improve','criteria','s-crit-assist-status','criteria')",
        template_onchange="insertTemplate(this, {criteria:'#criteria', effort_prompt:'#effort_prompt'}, null, 's-crit-assist-status')")
    searches_advanced = advanced_details_html(
        summary="Advanced: edit your searches directly",
        id_="ss-advanced", open_=searches_has_content,
        body=f"""{SROW_HEAD_HTML}
          <div id="searches"></div>
          <button class="add" onclick="addSearch()">+ add search</button>
          <p class="hint">Each row is one job-board query per poll. Keep terms broad —
            the scoring model does the real filtering.</p>
          {SEARCH_HELP_HTML}""")
    criteria_advanced = advanced_details_html(
        summary="Advanced: write your own criteria",
        id_="s-crit-advanced", open_=criteria_has_content,
        body=f"""{assist_bar_criteria}
          <textarea id="criteria" rows="16" spellcheck="false"
            placeholder="{esc(PLACEHOLDER_CRITERIA)}"></textarea>
          <p class="hint">Free-form prompt for the scoring model: hard requirements,
            preferences, disqualifiers, compensation rules. Be explicit.</p>
          {HELP_PANEL_HTML}
          <div style="margin-top:18px">
            <span class="k acc">Effort prompt</span>
            <textarea id="effort_prompt" rows="5" spellcheck="false"
              placeholder="{esc(PLACEHOLDER_EFFORT)}"></textarea>
            <p class="hint">How the model should estimate workload/lifestyle per posting.
              Filled in automatically by the questions above, or write your own.</p>
          </div>""")
    interview_resume = interview_details_html(
        summary="No resume handy — or want to flesh it out? Answer a few questions",
        prefix="sr", questions=RESUME_INTERVIEW_QUESTIONS,
        endpoint="/api/resume/interview",
        targets={"markdown": "#editor"},
        status_id="sr-status", button_label="Draft my resume")
    assist_bar_resume = assist_bar_html(
        status_id="sr-assist-status",
        improve_onclick="improveField('#editor','/api/resume/improve','markdown','sr-assist-status','resume')",
        template_onchange="insertTemplate(this, {markdown:'#editor'}, RESUME_TEMPLATES_DATA)",
        templates=RESUME_TEMPLATES)

    # "usage" is always present (quota caps apply in household deployments
    # too — see dashboard_routes._usage_view); only "billing" is conditional
    # on config.BILLING_ENABLED, matching the pre-billing hardcoded JS array
    # literal byte-for-byte when billing is off (no 'billing' entry).
    tab_names = ["criteria", "resume", "notifications", "usage", "account"]
    usage_section = _usage_section_html(usage)
    billing_rail = ""
    billing_section = ""
    if billing is not None:
        tab_names.append("billing")
        billing_rail = '\n    <a href="#billing" data-tab="billing">Billing</a>'
        billing_section = _billing_section_html(billing)
    tab_list_js = "['" + "','".join(tab_names) + "']"

    body = _PAGE.safe_substitute(
        nav=nav(user, "settings"),
        data=_js(data),
        topic=esc(user["ntfy_topic"]),
        ntfy_url=esc(ntfy_public_url),
        ntfy_verified_line=ntfy_verified_line,
        email=esc(user["email"]),
        interview_criteria=interview_criteria,
        criteria_advanced=criteria_advanced,
        search_interview=search_interview,
        searches_advanced=searches_advanced,
        interview_resume=interview_resume,
        assist_bar_resume=assist_bar_resume,
        assist_templates_js=assist_templates_js() + resume_templates_js(),
        assist_js=ASSIST_JS + location_combobox_js(),
        usage_section=usage_section,
        billing_rail=billing_rail,
        billing_section=billing_section,
        tab_list=tab_list_js,
    )
    css = SETTINGS_CSS + (
        billing_ui.BILLING_CSS + billing_ui.BETA_BANNER_CSS
        if billing is not None else "")
    return page("Settings", body, css)
