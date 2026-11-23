"""All settings come from environment variables (see .env.example)."""
from __future__ import annotations

import os
from pathlib import Path


def _env(name: str, default: str | None = None) -> str:
    value = os.getenv(name, default)
    if value is None or value == "":
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


def source_pg_params() -> dict:
    return {
        "host": _env("SOURCE_PG_HOST", "localhost"),
        "port": int(_env("SOURCE_PG_PORT", "5433")),
        "dbname": _env("SOURCE_PG_DB", "streampulse"),
        "user": _env("SOURCE_PG_USER", "streampulse"),
        "password": _env("SOURCE_PG_PASSWORD"),
    }


def s3_bucket() -> str:
    return _env("S3_BUCKET")


def s3_prefix() -> str:
    return _env("S3_PREFIX", "raw").strip("/")


def s3_endpoint_url() -> str | None:
    """S3-compatible endpoint (local data lake). None = real AWS S3."""
    return os.getenv("S3_ENDPOINT_URL") or None


def s3_client():
    import boto3

    return boto3.client("s3", endpoint_url=s3_endpoint_url())


def data_dir() -> Path:
    return Path(_env("STREAMPULSE_DATA_DIR", "data"))


def snowflake_params() -> dict:
    return {
        "account": _env("SNOWFLAKE_ACCOUNT"),
        "user": _env("SNOWFLAKE_USER"),
        "role": _env("SNOWFLAKE_ROLE", "STREAMPULSE_ROLE"),
        "warehouse": _env("SNOWFLAKE_WAREHOUSE", "STREAMPULSE_WH"),
        "database": _env("SNOWFLAKE_DATABASE", "STREAMPULSE"),
        "private_key_path": _env("SNOWFLAKE_PRIVATE_KEY_PATH"),
    }
