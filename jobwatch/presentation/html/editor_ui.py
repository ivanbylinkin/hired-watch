"""Editor page for a single tailored document (resume or cover letter).

Reached from the 'Edit online' ntfy button (?at= action token, no session)
or the dashboard 'edit' links (session cookie). Toast UI edits the doc's
markdown source; saving re-renders the pdf/docx in place under the same
filenames, so every previously sent link keeps working.
"""
import json
import urllib.parse
from string import Template

from .templates import esc, masthead, page

EDITOR_CSS = """
.edwrap{max-width:880px;margin:0 auto;padding:26px 24px 80px}
.edhead{display:flex;align-items:baseline;gap:18px;flex-wrap:wrap;
  padding-bottom:16px;border-bottom:1px solid var(--rule)}
.edhead .spacer{flex:1}
.edhead .fname{font-family:var(--mono);font-size:11.5px;color:var(--faint);
  letter-spacing:.04em;overflow-wrap:anywhere}
.edtitle{margin:26px 0 4px}
.edbar{display:flex;align-items:center;gap:14px;flex-wrap:wrap;margin:18px 0}
.edbar .status{font-family:var(--mono);font-size:12px;color:var(--muted)}
.edbar .status.ok{color:var(--ok)}
.edbar .status.err{color:var(--danger)}
#editor{margin-top:6px}
.toastui-editor-defaultUI{border-color:var(--rule)!important}
.toastui-editor-dark .toastui-editor-defaultUI-toolbar{background:var(--surface)!important;
  border-color:var(--rule)!important}
.toastui-editor-dark .toastui-editor-md-container,
.toastui-editor-dark .toastui-editor-ww-container{background:var(--surface)!important}
"""

_PAGE = Template("""
<div class="edwrap rise">
  <header class="edhead">
    <a href="/" style="text-decoration:none">$masthead</a>
    <span class="spacer"></span>
    <span class="fname">$fname</span>
  </header>

  <h1 class="edtitle">$doc_title</h1>
  <p class="hint" style="color:var(--muted);margin:0 0 8px">
    Edits re-render the PDF$and_docx in place — existing download links and
    notification attachments always point at the latest version.</p>

  <div class="edbar">
    <button class="btn primary" id="save-btn" onclick="saveDoc()">Save &amp; re-render</button>
    <a class="btn" id="dl-pdf" href="#">Download PDF</a>
    $docx_btn
    <span class="status" id="status"></span>
  </div>

  <div id="editor"></div>
</div>

<link rel="stylesheet" href="/static/toastui/toastui-editor.min.css">
<link rel="stylesheet" href="/static/toastui/toastui-editor-dark.min.css">
<script src="/static/toastui/toastui-editor-all.min.js"></script>
<script>
const initialMd = $md_js;
const PDF_NAME = $pdf_name_js;
const DOCX_NAME = $docx_name_js;
const AT = new URLSearchParams(location.search).get('at') || '';

function docUrl(kind, name){
  let u = '/' + kind + '/' + name;
  const q = [];
  if (AT) q.push('at=' + encodeURIComponent(AT));
  return q.length ? u + '?' + q.join('&') : u;
}
function refreshLinks(bust){
  const pdf = document.getElementById('dl-pdf');
  pdf.href = docUrl('pdf', PDF_NAME) + (bust ? (AT ? '&' : '?') + 'v=' + Date.now() : '');
  const docx = document.getElementById('dl-docx');
  if (docx) docx.href = docUrl('docx', DOCX_NAME);
}
refreshLinks(false);

const editor = new toastui.Editor({
  el: document.getElementById('editor'),
  height: '640px',
  initialEditType: 'wysiwyg',
  usageStatistics: false,
  theme: 'dark',
  initialValue: initialMd,
});

let dirty = false;
function setStatus(msg, cls){
  const el = document.getElementById('status');
  el.textContent = msg; el.className = 'status ' + (cls || '');
}
editor.on('change', () => { dirty = true; setStatus('unsaved changes', ''); });
window.addEventListener('beforeunload', e => { if (dirty) e.preventDefault(); });

async function saveDoc(){
  const btn = document.getElementById('save-btn');
  btn.disabled = true;
  setStatus('saving — re-rendering PDF…', '');
  try {
    const r = await fetch('/api/edit/' + PDF_NAME + (AT ? '?at=' + encodeURIComponent(AT) : ''), {
      method: 'PUT',
      headers: {'Content-Type': 'text/markdown'},
      body: editor.getMarkdown(),
    });
    const msg = await r.text();
    if (r.ok){
      dirty = false;
      setStatus(msg + ' ✓', 'ok');
      refreshLinks(true);
    } else setStatus(msg, 'err');
  } catch(e){ setStatus('save failed: ' + e, 'err'); }
  btn.disabled = false;
}

document.addEventListener('keydown', e => {
  if ((e.metaKey || e.ctrlKey) && e.key === 's'){ e.preventDefault(); saveDoc(); }
});
</script>
""")


def _js(value) -> str:
    # <\/ so markdown containing "</script>" can't break out of the script tag
    return json.dumps(value).replace("</", "<\\/")


def render_editor(pdf_name: str, md_text: str, kind: str,
                  docx_name: str | None) -> str:
    doc_title = ("Editing cover letter" if kind == "cover"
                 else "Editing tailored resume")
    quoted_pdf = urllib.parse.quote(pdf_name)
    quoted_docx = urllib.parse.quote(docx_name) if docx_name else ""
    docx_btn = ('<a class="btn" id="dl-docx" href="#">Download DOCX</a>'
                if docx_name else "")
    body = _PAGE.safe_substitute(
        masthead=masthead(24),
        fname=esc(pdf_name),
        doc_title=doc_title,
        and_docx="/DOCX" if docx_name else "",
        docx_btn=docx_btn,
        md_js=_js(md_text),
        pdf_name_js=_js(quoted_pdf),
        docx_name_js=_js(quoted_docx),
    )
    # the URL carries the action token — never leak it via Referer
    return page(doc_title, body, extra_css=EDITOR_CSS,
                extra_head='<meta name="referrer" content="no-referrer">')
