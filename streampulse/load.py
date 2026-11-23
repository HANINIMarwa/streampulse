"""Stage 3 — Load: move the lake files into Snowflake RAW tables.

For each file: download it from the data lake, PUT it into a Snowflake internal stage
(same relative path), then COPY INTO the RAW table. PURGE removes the staged copy after
loading — the lake keeps the history.

RAW tables are append-only: every extracted version of a row is kept, plus lineage
columns (_source_file, _loaded_at). Deduplication happens later, in dbt staging models.
Snowflake remembers which files a table already loaded, so re-running COPY is idempotent.
"""
from __future__ import annotations

import logging
import shutil
from pathlib import Path, PurePosixPath

from streampulse.schema import METADATA_COLUMNS, TABLES

log = logging.getLogger(__name__)

STAGE = "RAW.LANDING_STAGE"


def build_create_table_sql(table: str) -> str:
    cols = [f"{c.name} {c.snowflake_type}" for c in TABLES[table]]
    cols += [f"{name} {typ}" for name, typ in METADATA_COLUMNS]
    return f"CREATE TABLE IF NOT EXISTS RAW.{table.upper()} (\n  " + ",\n  ".join(cols) + "\n)"


def build_put_sql(local_file: str, relative_key: str) -> str:
    stage_dir = str(PurePosixPath(relative_key).parent)
    # Quotes are needed because the path contains '=' (load_date=YYYY-MM-DD)
    return (f"PUT 'file://{Path(local_file).as_posix()}' '@{STAGE}/{stage_dir}/' "
            f"AUTO_COMPRESS = FALSE OVERWRITE = TRUE")


def build_copy_sql(table: str, relative_keys: list[str]) -> str:
    target_cols = [c.name for c in TABLES[table]] + [name for name, _ in METADATA_COLUMNS]
    # $1 is the Parquet record; cast each field to the RAW column type
    select = [f"$1:{c.name}::{c.snowflake_type}" for c in TABLES[table]]
    select += ["METADATA$FILENAME", "METADATA$START_SCAN_TIME::TIMESTAMP_NTZ"]
    files = ", ".join(f"'{k}'" for k in relative_keys)
    return (
        f"COPY INTO RAW.{table.upper()} ({', '.join(target_cols)})\n"
        f"FROM (SELECT {', '.join(select)} FROM @{STAGE})\n"
        f"FILES = ({files})\n"
        f"FILE_FORMAT = (TYPE = PARQUET USE_LOGICAL_TYPE = TRUE)\n"
        f"ON_ERROR = ABORT_STATEMENT\n"
        f"PURGE = TRUE"
    )


def snowflake_connection():
    import snowflake.connector
    from cryptography.hazmat.primitives import serialization

    from streampulse.config import snowflake_params

    params = snowflake_params()
    with open(params.pop("private_key_path"), "rb") as fh:
        key = serialization.load_pem_private_key(fh.read(), password=None)
    der = key.private_bytes(
        encoding=serialization.Encoding.DER,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    return snowflake.connector.connect(private_key=der, schema="RAW", **params)


def copy_into_raw(table: str, relative_keys: list[str], work_dir: Path) -> int:
    """Create the RAW table if needed, stage the lake files in Snowflake and COPY them."""
    from streampulse.stage import download_files

    if not relative_keys:
        log.info("No new files for %s, nothing to load", table)
        return 0
    local_files = download_files(relative_keys, work_dir)
    loaded = 0
    try:
        with snowflake_connection() as conn, conn.cursor() as cur:
            cur.execute(build_create_table_sql(table))
            for local, rel in zip(local_files, relative_keys, strict=True):
                cur.execute(build_put_sql(str(local), rel))
            # COPY accepts at most 1000 files per FILES list
            for i in range(0, len(relative_keys), 1000):
                cur.execute(build_copy_sql(table, relative_keys[i:i + 1000]))
                for row in cur.fetchall():
                    # One row per file: (file, status, rows_parsed, rows_loaded, ...).
                    # A single-column row means "0 files processed" (already loaded).
                    if len(row) > 3 and isinstance(row[3], int):
                        loaded += row[3]
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)
    log.info("Loaded %s rows into RAW.%s", loaded, table.upper())
    return loaded
