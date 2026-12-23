"""Markdown -> PDF (pandoc + weasyprint) / DOCX (pandoc) rendering.

Extracted out of jobwatch/tailor.py: these are pure render helpers with no
LLM/tailoring logic — tailor.py imports them back under the same names
(render_pdf, render_docx) so its own module-attribute calls, and tests that
monkeypatch `tailor.render_pdf`/`tailor.render_docx`, keep working.
"""
import logging
import subprocess
from pathlib import Path

log = logging.getLogger("jobwatch.tailor")

# resume.css sets `html { font-size: 8.4pt }` and expresses every other size in
# rem, so overriding this one value rescales the whole document. Keep in sync
# with render/resume.css.
_BASE_FONT_PT = 8.4


def render_pdf(md_path: Path, pdf_path: Path, css_name: str = "resume.css",
               font_scale: float = 1.0) -> bool:
    """markdown -> styled HTML (pandoc) -> PDF (weasyprint).

    font_scale < 1.0 shrinks the whole document typographically by overriding
    the root font-size — used by tailor_resume's last-resort rescue to pull a
    slight overflow back onto the page without re-cutting content."""
    css = Path(__file__).parent.parent.parent / "render" / css_name
    html_path = md_path.with_suffix(".html")
    try:
        subprocess.run(
            ["pandoc", str(md_path), "-s", "-o", str(html_path),
             "--metadata", "title= ", "-c", str(css), "--embed-resources"],
            check=True, capture_output=True, timeout=60,
        )
        if font_scale != 1.0:
            # Injected last so it wins the cascade over the embedded stylesheet.
            override = (f"<style>html{{font-size:"
                        f"{_BASE_FONT_PT * font_scale:.3f}pt}}</style>")
            html = html_path.read_text(encoding="utf-8")
            if "</head>" in html:
                html = html.replace("</head>", override + "</head>", 1)
            else:
                html = override + html
            html_path.write_text(html, encoding="utf-8")
        subprocess.run(
            ["weasyprint", str(html_path), str(pdf_path)],
            check=True, capture_output=True, timeout=120,
        )
        return True
    except subprocess.CalledProcessError as e:
        log.error("pdf render failed: %s", (e.stderr or b"").decode()[-2000:])
        return False
    except Exception:
        log.exception("pdf render failed")
        return False


def render_docx(md_path: Path, docx_path: Path) -> bool:
    """markdown -> docx (pandoc's native converter — no styling template, so
    output uses Word's default look; the point is editability, not parity
    with the PDF)."""
    try:
        subprocess.run(
            ["pandoc", str(md_path), "-o", str(docx_path)],
            check=True, capture_output=True, timeout=60,
        )
        return True
    except subprocess.CalledProcessError as e:
        log.error("docx render failed: %s", (e.stderr or b"").decode()[-2000:])
        return False
    except Exception:
        log.exception("docx render failed")
        return False


class PandocRenderer:
    """Adapter implementing domain.gateways.DocumentRenderer by delegating
    to the module-level functions above."""

    def render_pdf(self, md_path: Path, pdf_path: Path,
                  css_name: str = "resume.css", font_scale: float = 1.0) -> bool:
        return render_pdf(md_path, pdf_path, css_name, font_scale)

    def render_docx(self, md_path: Path, docx_path: Path) -> bool:
        return render_docx(md_path, docx_path)
