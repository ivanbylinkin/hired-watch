"""DocumentStore backends: local no-op semantics and the R2 sync/ensure/
delete logic exercised against a fake in-memory S3 client (no boto3 network,
no live bucket). Both point OUTPUT_DIR at a tmp_path so nothing touches the
real /data volume.
"""
import types

import pytest

from jobwatch.infrastructure import file_store


@pytest.fixture
def out_dir(tmp_path, monkeypatch):
    d = tmp_path / "tailored"
    d.mkdir()
    monkeypatch.setattr(file_store, "OUTPUT_DIR", d)
    return d


# --------------------------------------------------------------- local backend
def test_local_ensure_and_delete(out_dir):
    store = file_store.LocalDocumentStore()
    stub = "acme--eng--1"
    for ext in (".md", ".pdf", ".docx"):
        (out_dir / f"{stub}{ext}").write_bytes(b"x")

    assert store.ensure_local(f"{stub}.pdf") is True
    assert store.ensure_local("missing.pdf") is False
    store.sync_from_local(f"{stub}.pdf")  # no-op, must not raise

    store.delete(f"{stub}.pdf")
    for ext in (".md", ".pdf", ".docx", ".html"):
        assert not (out_dir / f"{stub}{ext}").exists()


# ------------------------------------------------------------------ r2 backend
class _FakeS3:
    """Minimal S3 stand-in: keys -> bytes, with the boto method surface the
    R2 store uses. head/download raise ClientError on a miss, like real boto."""

    def __init__(self):
        self.objects: dict[str, bytes] = {}

    def _miss(self, key):
        from botocore.exceptions import ClientError
        raise ClientError({"Error": {"Code": "404"}}, "GetObject")

    def upload_file(self, filename, bucket, key):
        with open(filename, "rb") as f:
            self.objects[key] = f.read()

    def download_file(self, bucket, key, filename):
        if key not in self.objects:
            self._miss(key)
        with open(filename, "wb") as f:
            f.write(self.objects[key])

    def delete_object(self, Bucket, Key):
        self.objects.pop(Key, None)

    def head_object(self, Bucket, Key):
        if Key not in self.objects:
            self._miss(Key)
        return {}


@pytest.fixture
def r2(monkeypatch, out_dir):
    fake = _FakeS3()
    # R2DocumentStore.__init__ does `import boto3` and calls boto3.client(...)
    monkeypatch.setitem(
        __import__("sys").modules, "boto3",
        types.SimpleNamespace(client=lambda *a, **k: fake))
    store = file_store.R2DocumentStore(
        "bucket", "https://x.r2.cloudflarestorage.com", "ak", "sk", "tailored/")
    return store, fake, out_dir


def test_r2_sync_uploads_existing_siblings(r2):
    store, fake, out_dir = r2
    stub = "acme--eng--1"
    (out_dir / f"{stub}.md").write_bytes(b"md")
    (out_dir / f"{stub}.pdf").write_bytes(b"pdf")
    # no .docx on disk (e.g. docx render failed) -> must be skipped, not error

    store.sync_from_local(f"{stub}.pdf")

    assert fake.objects["tailored/acme--eng--1.md"] == b"md"
    assert fake.objects["tailored/acme--eng--1.pdf"] == b"pdf"
    assert "tailored/acme--eng--1.docx" not in fake.objects


def test_r2_ensure_local_downloads_when_missing(r2):
    store, fake, out_dir = r2
    fake.objects["tailored/x.pdf"] = b"remote-pdf"

    assert not (out_dir / "x.pdf").exists()
    assert store.ensure_local("x.pdf") is True
    assert (out_dir / "x.pdf").read_bytes() == b"remote-pdf"
    # no leftover .part temp file
    assert not (out_dir / "x.pdf.part").exists()


def test_r2_ensure_local_true_when_already_cached(r2):
    store, fake, out_dir = r2
    (out_dir / "x.pdf").write_bytes(b"local")
    # not in R2 at all — but present locally, so no download needed
    assert store.ensure_local("x.pdf") is True
    assert (out_dir / "x.pdf").read_bytes() == b"local"


def test_r2_ensure_local_false_when_absent_everywhere(r2):
    store, fake, out_dir = r2
    assert store.ensure_local("nope.pdf") is False
    assert not (out_dir / "nope.pdf").exists()
    assert not (out_dir / "nope.pdf.part").exists()


def test_r2_delete_removes_local_and_remote(r2):
    store, fake, out_dir = r2
    stub = "acme--eng--1"
    (out_dir / f"{stub}.pdf").write_bytes(b"pdf")
    fake.objects[f"tailored/{stub}.pdf"] = b"pdf"
    fake.objects[f"tailored/{stub}.md"] = b"md"

    store.delete(f"{stub}.pdf")

    assert not (out_dir / f"{stub}.pdf").exists()
    assert fake.objects == {}  # every sibling key removed
