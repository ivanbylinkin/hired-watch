"""DocumentStore implementations for tailored resume/cover-letter files.

The renderers (infrastructure/tailoring.py, cover_letters.py) always write to
config.TAILOR_OUTPUT_DIR because pandoc/weasyprint need real filesystem paths.
A DocumentStore syncs that dir to a durable backing store so the files survive
a host/volume migration.

Two backends, chosen by config.DOC_STORE_BACKEND via build_document_store():

  local — TAILOR_OUTPUT_DIR is itself the durable store (the pre-R2 behavior).
          sync_from_local/ensure_local are no-ops; delete() unlinks siblings.
  r2    — Cloudflare R2 (S3-compatible) is the source of truth; the local dir
          is an ephemeral render/serve cache. sync uploads, ensure downloads,
          delete removes from both.

Each tailoring/cover run writes up to four siblings sharing one stub:
{stub}.md (source), {stub}.html (pandoc intermediate), {stub}.pdf, {stub}.docx.
delete() removes all four so a deleted account leaves nothing behind.
"""
import logging
from pathlib import Path

from ..container import config

log = logging.getLogger("jobwatch.infrastructure.document_store")

OUTPUT_DIR = config.TAILOR_OUTPUT_DIR
_EXTENSIONS = (".pdf", ".docx", ".md", ".html")


def _siblings(filename: str) -> list[str]:
    """Every extension sharing `filename`'s stub."""
    stub = Path(filename).stem
    return [f"{stub}{ext}" for ext in _EXTENSIONS]


class LocalDocumentStore:
    """TAILOR_OUTPUT_DIR is the durable store — nothing to sync."""

    def sync_from_local(self, filename: str) -> None:
        return None

    def ensure_local(self, filename: str) -> bool:
        return (OUTPUT_DIR / filename).is_file()

    def delete(self, filename: str) -> None:
        for name in _siblings(filename):
            (OUTPUT_DIR / name).unlink(missing_ok=True)


class R2DocumentStore:
    """Cloudflare R2 (S3 API) as the source of truth; TAILOR_OUTPUT_DIR is a
    local render/serve cache. boto3 is imported lazily so the local backend
    and the test suite never need it installed."""

    def __init__(self, bucket: str, endpoint_url: str, access_key: str,
                 secret_key: str, prefix: str = "tailored/"):
        import boto3  # lazy: only the r2 backend requires it
        from botocore.config import Config as BotoConfig

        self._bucket = bucket
        self._prefix = prefix
        # R2 has no regions; "auto" + path/virtual addressing per boto default.
        self._s3 = boto3.client(
            "s3",
            endpoint_url=endpoint_url,
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            region_name="auto",
            config=BotoConfig(retries={"max_attempts": 3, "mode": "standard"}),
        )

    def _key(self, filename: str) -> str:
        return f"{self._prefix}{filename}"

    def sync_from_local(self, filename: str) -> None:
        for name in _siblings(filename):
            path = OUTPUT_DIR / name
            if not path.is_file():
                continue  # e.g. docx render failed, or no .html produced
            try:
                self._s3.upload_file(str(path), self._bucket, self._key(name))
            except Exception:
                log.exception("r2 upload failed for %s", name)

    def ensure_local(self, filename: str) -> bool:
        path = OUTPUT_DIR / filename
        if path.is_file():
            return True
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".part")
        try:
            self._s3.download_file(self._bucket, self._key(filename), str(tmp))
        except Exception as e:
            # 404 or transient error — caller treats a False as "not found"
            from botocore.exceptions import ClientError
            if not isinstance(e, ClientError):
                log.exception("r2 download failed for %s", filename)
            tmp.unlink(missing_ok=True)
            return False
        tmp.replace(path)  # atomic: a concurrent serve never sees a partial
        return True

    def delete(self, filename: str) -> None:
        for name in _siblings(filename):
            (OUTPUT_DIR / name).unlink(missing_ok=True)
            try:
                self._s3.delete_object(Bucket=self._bucket, Key=self._key(name))
            except Exception:
                log.exception("r2 delete failed for %s", name)


def build_document_store():
    """Pick the backend from config.DOC_STORE_BACKEND. Defaults to local."""
    if config.DOC_STORE_BACKEND == "r2":
        missing = [n for n, v in (
            ("R2_BUCKET", config.R2_BUCKET),
            ("R2_ENDPOINT_URL", config.R2_ENDPOINT_URL),
            ("R2_ACCESS_KEY_ID", config.R2_ACCESS_KEY_ID),
            ("R2_SECRET_ACCESS_KEY", config.R2_SECRET_ACCESS_KEY),
        ) if not v]
        if missing:
            raise RuntimeError(
                f"DOC_STORE_BACKEND=r2 but missing env: {', '.join(missing)}")
        log.info("document store: R2 bucket=%s prefix=%s",
                 config.R2_BUCKET, config.R2_PREFIX)
        return R2DocumentStore(
            config.R2_BUCKET, config.R2_ENDPOINT_URL, config.R2_ACCESS_KEY_ID,
            config.R2_SECRET_ACCESS_KEY, config.R2_PREFIX)
    return LocalDocumentStore()
