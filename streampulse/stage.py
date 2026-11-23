"""Stage 2 — Stage: upload the Parquet files to the data lake (S3 API).

Layout:  s3://<bucket>/<prefix>/<table>/load_date=YYYY-MM-DD/<run_tag>_part_0000.parquet
The lake is the immutable history of everything we extracted (replayable at any time).
Works with any S3-compatible store: the local SeaweedFS container by default, or AWS S3.
"""
from __future__ import annotations

import logging
import re
from datetime import datetime
from pathlib import Path

log = logging.getLogger(__name__)


def run_tag_from(run_id: str) -> str:
    """Airflow run ids contain ':' and '+'; keep a filesystem/S3-safe version."""
    return re.sub(r"[^A-Za-z0-9_-]", "_", run_id)


def s3_key(prefix: str, table: str, load_date: str, run_tag: str, local_file: str) -> str:
    return f"{prefix}/{table}/load_date={load_date}/{run_tag}_{Path(local_file).name}"


def ensure_bucket(s3, bucket: str) -> None:
    existing = {b["Name"] for b in s3.list_buckets().get("Buckets", [])}
    if bucket not in existing:
        s3.create_bucket(Bucket=bucket)
        log.info("Created bucket %s", bucket)


def upload_files(table: str, files: list[str], run_tag: str, load_ts: datetime,
                 delete_local: bool = True) -> list[str]:
    """Upload files and return their keys *relative to the prefix* (e.g. users/load_date=.../x.parquet)."""
    from streampulse.config import s3_bucket, s3_client, s3_prefix

    bucket, prefix = s3_bucket(), s3_prefix()
    s3 = s3_client()
    ensure_bucket(s3, bucket)
    relative_keys = []
    for f in files:
        key = s3_key(prefix, table, load_ts.strftime("%Y-%m-%d"), run_tag, f)
        s3.upload_file(f, bucket, key)
        relative_keys.append(key[len(prefix) + 1:])
    # Delete only once everything is uploaded, so a retry can re-upload all files
    if delete_local:
        for f in files:
            Path(f).unlink(missing_ok=True)
    log.info("Uploaded %s file(s) for %s to s3://%s/%s/", len(files), table, bucket, prefix)
    return relative_keys


def download_files(relative_keys: list[str], dest_dir: Path) -> list[Path]:
    """Fetch lake files back to local disk (used by the load stage)."""
    from streampulse.config import s3_bucket, s3_client, s3_prefix

    s3 = s3_client()
    dest_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for rel in relative_keys:
        local = dest_dir / Path(rel).name
        s3.download_file(s3_bucket(), f"{s3_prefix()}/{rel}", str(local))
        paths.append(local)
    return paths
