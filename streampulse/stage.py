"""Stage 2 — Stage: upload the Parquet files to the S3 data lake.

Layout:  s3://<bucket>/<prefix>/<table>/load_date=YYYY-MM-DD/<run_tag>_part_0000.parquet
The S3 copy is the immutable history of everything we extracted (replayable at any time).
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


def upload_files(table: str, files: list[str], run_tag: str, load_ts: datetime,
                 delete_local: bool = True) -> list[str]:
    """Upload files and return their keys *relative to the prefix* (what the Snowflake stage sees)."""
    import boto3

    from streampulse.config import s3_bucket, s3_prefix

    bucket, prefix = s3_bucket(), s3_prefix()
    s3 = boto3.client("s3")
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
