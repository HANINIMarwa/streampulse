"""Stage 1 — Extract: read new/changed rows from PostgreSQL and write them as Parquet files.

Incremental on `updated_at` with a half-open window (watermark_from, watermark_to].
A server-side cursor streams rows in chunks, so millions of rows never sit in memory at once.
"""
from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from streampulse.schema import TABLES, arrow_schema, column_names

log = logging.getLogger(__name__)


def to_arrow(table: str, df: pd.DataFrame) -> pa.Table:
    """Convert a raw Postgres batch to an Arrow table with the canonical schema.

    Timestamps become naive UTC (Snowflake TIMESTAMP_NTZ), UUIDs and decimals are normalised.
    """
    df = df.copy()
    for col in TABLES[table]:
        if pa.types.is_timestamp(col.arrow_type):
            df[col.name] = pd.to_datetime(df[col.name], utc=True).dt.tz_convert(None).astype("datetime64[us]")
        elif pa.types.is_date(col.arrow_type):
            df[col.name] = pd.to_datetime(df[col.name]).dt.date
        elif pa.types.is_floating(col.arrow_type):
            df[col.name] = pd.to_numeric(df[col.name]).astype(float)
        elif col.name == "session_id":
            df[col.name] = df[col.name].astype(str)
    return pa.Table.from_pandas(df, schema=arrow_schema(table), preserve_index=False)


def build_extract_query(table: str) -> str:
    cols = ", ".join(column_names(table))
    return (f"SELECT {cols} FROM {table} "
            f"WHERE updated_at > %(wm_from)s AND updated_at <= %(wm_to)s "
            f"ORDER BY updated_at")


def extract_table(table: str, wm_from: datetime, wm_to: datetime, out_dir: Path,
                  chunk_rows: int = 250_000) -> dict:
    import psycopg2

    from streampulse.config import source_pg_params

    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("*.parquet"):  # leftovers from a failed attempt
        old.unlink()
    cols = column_names(table)
    files: list[str] = []
    rows = 0
    conn = psycopg2.connect(**source_pg_params())
    try:
        # Named cursor = server-side cursor: Postgres streams rows instead of sending all at once
        with conn.cursor(name=f"streampulse_extract_{table}") as cur:
            cur.itersize = chunk_rows
            cur.execute(build_extract_query(table), {"wm_from": wm_from, "wm_to": wm_to})
            part = 0
            while batch := cur.fetchmany(chunk_rows):
                path = out_dir / f"part_{part:04d}.parquet"
                pq.write_table(to_arrow(table, pd.DataFrame(batch, columns=cols)), path, compression="snappy")
                files.append(str(path))
                rows += len(batch)
                part += 1
    finally:
        conn.close()
    log.info("Extracted %s rows from %s into %s file(s)", rows, table, len(files))
    return {"table": table, "rows": rows, "files": files}
