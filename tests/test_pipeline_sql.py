from datetime import datetime

import pandas as pd
import pyarrow as pa

from streampulse.extract import build_extract_query, to_arrow
from streampulse.load import build_copy_sql, build_create_table_sql, build_put_sql
from streampulse.schema import TABLE_NAMES, column_names
from streampulse.stage import run_tag_from, s3_key


def test_extract_query_is_incremental_on_updated_at():
    sql = build_extract_query("users")
    assert "updated_at > %(wm_from)s AND updated_at <= %(wm_to)s" in sql
    assert all(c in sql for c in column_names("users"))


def test_copy_sql_covers_every_column_and_lineage():
    for table in TABLE_NAMES:
        sql = build_copy_sql(table, [f"{table}/load_date=2026-11-01/x_part_0000.parquet"])
        assert f"COPY INTO RAW.{table.upper()}" in sql
        for col in column_names(table):
            assert f"$1:{col}::" in sql
        assert "METADATA$FILENAME" in sql
        assert "_loaded_at" in build_create_table_sql(table)


def test_put_keeps_the_lake_layout_in_the_stage():
    sql = build_put_sql("/opt/airflow/data/load/x/users/r1_part_0000.parquet",
                        "users/load_date=2026-11-01/r1_part_0000.parquet")
    assert sql.startswith("PUT 'file:///opt/airflow/data/load/x/users/r1_part_0000.parquet'")
    assert "'@RAW.LANDING_STAGE/users/load_date=2026-11-01/'" in sql
    assert "AUTO_COMPRESS = FALSE" in sql


def test_to_arrow_normalises_types():
    df = pd.DataFrame({
        "subscription_id": [1], "user_id": [10], "plan": ["basic"],
        "monthly_price": [7.99], "status": ["active"],
        "start_date": [datetime(2026, 1, 1).date()], "end_date": [None],
        "updated_at": [pd.Timestamp("2026-11-01T10:00:00+01:00")],
    })
    table = to_arrow("subscriptions", df)
    assert table.schema.field("updated_at").type == pa.timestamp("us")
    assert table.column("updated_at")[0].as_py() == datetime(2026, 11, 1, 9, 0)  # converted to UTC
    assert table.column("end_date")[0].as_py() is None


def test_s3_layout():
    tag = run_tag_from("scheduled__2026-11-01T10:00:00+00:00")
    assert ":" not in tag and "+" not in tag
    key = s3_key("raw", "watch_events", "2026-11-01", tag, "/tmp/part_0000.parquet")
    assert key == f"raw/watch_events/load_date=2026-11-01/{tag}_part_0000.parquet"
