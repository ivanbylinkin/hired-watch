"""Save an online edit to a tailored document and re-render its pdf/docx in
place. From app.py's former PUT /api/edit/{name} handler (the "editor save"
branch of the shared _edit_doc guard — GET /edit/{name} keeps its own
read-only ownership check inline in the route, since it also has to decide
whether to show the "editing unavailable" page for docs with no tracked .md
source, a presentation-level branch).

MAX_EDIT_CHARS is re-checked here rather than the route, mirroring
SaveResume: the route reads a raw request body, not a validated pydantic
model, so the cap has to live wherever the body actually gets read.
"""
from pathlib import Path

from ..domain.gateways import DocumentStore
from ..domain.repositories import TailorHistoryRepo
from ._dto import RerenderDocumentCommand, RerenderDocumentResult

MAX_EDIT_CHARS = 200_000  # weasyprint work is bounded by input size


class RerenderDocument:
    def __init__(self, history: TailorHistoryRepo, tailoring, output_dir: Path,
                docstore: DocumentStore, max_edit_chars: int = MAX_EDIT_CHARS):
        self._history = history
        self._docstore = docstore
        # `tailoring` exposes .rerender(...) — a wider surface than the
        # domain.gateways.TailoringLLM Protocol declares (that Protocol is
        # just .generate()); see infrastructure/tailoring.py's
        # TailoringLLMService docstring for why tailor.py's file-output
        # orchestration wasn't split out into its own gateway.
        self._tailoring = tailoring
        self._output_dir = output_dir
        self._max_edit_chars = max_edit_chars

    def execute(self, cmd: RerenderDocumentCommand) -> RerenderDocumentResult:
        meta = self._history.pdf_meta(cmd.name)
        if not meta or meta["user_id"] != cmd.user_id:
            return RerenderDocumentResult(ok=False, reason="not_found",
                                          message="not found")

        # Pull the markdown source (and the pdf/docx we'll overwrite in place)
        # down from the store if this container hasn't rendered them locally.
        md_name = Path(cmd.name).with_suffix(".md").name
        self._docstore.ensure_local(md_name)
        md_path = (self._output_dir / cmd.name).with_suffix(".md")
        if not md_path.is_file():
            return RerenderDocumentResult(
                ok=False, reason="no_source",
                message="no editable source for this document")
        self._docstore.ensure_local(cmd.name)  # the pdf, overwritten in place
        if meta.get("docx_filename"):
            self._docstore.ensure_local(meta["docx_filename"])

        if len(cmd.markdown) > self._max_edit_chars:
            return RerenderDocumentResult(
                ok=False, reason="too_large",
                message=f"document too large ({self._max_edit_chars} chars max)")

        css_name = "cover.css" if meta.get("kind") == "cover" else "resume.css"
        docx_path = self._output_dir / meta["docx_filename"] \
            if meta.get("docx_filename") else None

        ok, msg = self._tailoring.rerender(
            md_path, self._output_dir / cmd.name, docx_path, cmd.markdown, css_name)
        if not ok:
            return RerenderDocumentResult(ok=False, reason="render_failed", message=msg)
        # Push the edited md + re-rendered pdf/docx back to durable storage.
        self._docstore.sync_from_local(cmd.name)
        return RerenderDocumentResult(ok=True, message=msg)
