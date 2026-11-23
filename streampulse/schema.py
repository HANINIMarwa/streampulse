"""Single source of truth for the tables that move through the pipeline.

The same column list drives: the Postgres extract query, the Parquet schema,
the Snowflake RAW table DDL and the COPY INTO statement.
"""
from __future__ import annotations

from dataclasses import dataclass

import pyarrow as pa


@dataclass(frozen=True)
class Column:
    name: str
    snowflake_type: str
    arrow_type: pa.DataType


TIMESTAMP = pa.timestamp("us")  # naive UTC

TABLES: dict[str, list[Column]] = {
    "users": [
        Column("user_id", "NUMBER(38,0)", pa.int64()),
        Column("email", "VARCHAR", pa.string()),
        Column("full_name", "VARCHAR", pa.string()),
        Column("country", "VARCHAR(2)", pa.string()),
        Column("birth_year", "NUMBER(4,0)", pa.int64()),
        Column("plan", "VARCHAR", pa.string()),
        Column("signup_ts", "TIMESTAMP_NTZ", TIMESTAMP),
        Column("updated_at", "TIMESTAMP_NTZ", TIMESTAMP),
    ],
    "content": [
        Column("content_id", "NUMBER(38,0)", pa.int64()),
        Column("title", "VARCHAR", pa.string()),
        Column("content_type", "VARCHAR", pa.string()),
        Column("genre", "VARCHAR", pa.string()),
        Column("release_year", "NUMBER(4,0)", pa.int64()),
        Column("duration_sec", "NUMBER(38,0)", pa.int64()),
        Column("language", "VARCHAR", pa.string()),
        Column("is_original", "BOOLEAN", pa.bool_()),
        Column("updated_at", "TIMESTAMP_NTZ", TIMESTAMP),
    ],
    "subscriptions": [
        Column("subscription_id", "NUMBER(38,0)", pa.int64()),
        Column("user_id", "NUMBER(38,0)", pa.int64()),
        Column("plan", "VARCHAR", pa.string()),
        Column("monthly_price", "NUMBER(6,2)", pa.float64()),
        Column("status", "VARCHAR", pa.string()),
        Column("start_date", "DATE", pa.date32()),
        Column("end_date", "DATE", pa.date32()),
        Column("updated_at", "TIMESTAMP_NTZ", TIMESTAMP),
    ],
    "watch_events": [
        Column("event_id", "NUMBER(38,0)", pa.int64()),
        Column("session_id", "VARCHAR(36)", pa.string()),
        Column("user_id", "NUMBER(38,0)", pa.int64()),
        Column("content_id", "NUMBER(38,0)", pa.int64()),
        Column("event_type", "VARCHAR", pa.string()),
        Column("event_ts", "TIMESTAMP_NTZ", TIMESTAMP),
        Column("position_sec", "NUMBER(38,0)", pa.int64()),
        Column("device", "VARCHAR", pa.string()),
        Column("country", "VARCHAR(2)", pa.string()),
        Column("bitrate_kbps", "NUMBER(38,0)", pa.int64()),
        Column("buffering_ms", "NUMBER(38,0)", pa.int64()),
        Column("updated_at", "TIMESTAMP_NTZ", TIMESTAMP),
    ],
}

# Users and content first: not required by Snowflake, but keeps logs readable.
TABLE_NAMES: list[str] = list(TABLES)

# Lineage columns added to every RAW table in Snowflake
METADATA_COLUMNS = [("_source_file", "VARCHAR"), ("_loaded_at", "TIMESTAMP_NTZ")]


def column_names(table: str) -> list[str]:
    return [c.name for c in TABLES[table]]


def arrow_schema(table: str) -> pa.Schema:
    return pa.schema([pa.field(c.name, c.arrow_type) for c in TABLES[table]])
