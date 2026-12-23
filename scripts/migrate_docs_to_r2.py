#!/usr/bin/env python3
"""One-time: upload every existing tailored doc from the local volume into R2.

Run this once after provisioning the R2 bucket, with the R2_* env vars set
and pointing TAILOR_OUTPUT_DIR at the directory that holds the recovered
files (the old server's /data/tailored). It uploads each file under
R2_PREFIX, skipping ones already present, and is safe to re-run.

  DOC_STORE_BACKEND=r2 \\
  R2_BUCKET=... R2_ENDPOINT_URL=... R2_ACCESS_KEY_ID=... R2_SECRET_ACCESS_KEY=... \\
  TAILOR_OUTPUT_DIR=/path/to/recovered/tailored \\
  python -m scripts.migrate_docs_to_r2 [--dry-run] [--overwrite]
"""
import argparse
import sys

from jobwatch.container import config
from jobwatch.infrastructure.file_store import R2DocumentStore


def _exists(store: R2DocumentStore, filename: str) -> bool:
    from botocore.exceptions import ClientError
    try:
        store._s3.head_object(Bucket=store._bucket, Key=store._key(filename))
        return True
    except ClientError:
        return False


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true",
                    help="list what would upload, change nothing")
    ap.add_argument("--overwrite", action="store_true",
                    help="upload even if the key already exists in R2")
    args = ap.parse_args()

    src = config.TAILOR_OUTPUT_DIR
    if not src.is_dir():
        print(f"source dir does not exist: {src}", file=sys.stderr)
        return 1
    if config.DOC_STORE_BACKEND != "r2":
        print("set DOC_STORE_BACKEND=r2 and the R2_* env vars", file=sys.stderr)
        return 1

    store = R2DocumentStore(
        config.R2_BUCKET, config.R2_ENDPOINT_URL, config.R2_ACCESS_KEY_ID,
        config.R2_SECRET_ACCESS_KEY, config.R2_PREFIX)

    files = sorted(p for p in src.iterdir() if p.is_file())
    uploaded = skipped = 0
    for path in files:
        key = store._key(path.name)
        if not args.overwrite and _exists(store, path.name):
            skipped += 1
            continue
        print(("would upload " if args.dry_run else "uploading ") + f"{path.name} -> {key}")
        if not args.dry_run:
            store._s3.upload_file(str(path), store._bucket, key)
        uploaded += 1

    print(f"\ndone: {uploaded} uploaded, {skipped} already present, "
          f"{len(files)} total in {src}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
