"""
### StreamPulse ELT

Five stages, run every hour:

1. **extract** — new/changed rows from PostgreSQL → local Parquet (one mapped task per table)
2. **stage_to_s3** — Parquet → S3-compatible data lake (`raw/<table>/load_date=.../`)
3. **load_to_snowflake** — lake → Snowflake internal stage (`PUT`) → `COPY INTO` RAW tables,
   then advance the table's watermark
4. **dbt_run** — build staging → intermediate → marts models
5. **dbt_test** — data-quality tests on the models

The watermark (last extracted `updated_at`) is stored per table in an Airflow Variable and is only
moved forward **after** the load succeeded, so a failed run is simply re-extracted next time.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pendulum
from airflow.decorators import dag, task
from airflow.models import Variable
from airflow.operators.bash import BashOperator
from airflow.operators.python import get_current_context

from streampulse.schema import TABLE_NAMES

EPOCH = "1970-01-01T00:00:00+00:00"
DBT = "cd /opt/airflow/dbt && /home/airflow/dbt_venv/bin/dbt"


def watermark_key(table: str) -> str:
    return f"streampulse__watermark__{table}"


@dag(
    dag_id="streampulse_elt",
    schedule="@hourly",
    start_date=pendulum.datetime(2026, 1, 1, tz="UTC"),
    catchup=False,
    max_active_runs=1,
    default_args={"owner": "streampulse", "retries": 2, "retry_delay": timedelta(minutes=2)},
    tags=["streampulse", "elt"],
    doc_md=__doc__,
)
def streampulse_elt():

    @task
    def open_window() -> str:
        """Fix the upper bound of this run once, so retries extract exactly the same window."""
        return datetime.now(timezone.utc).isoformat()

    @task
    def extract(table: str, window_end: str) -> dict:
        from pathlib import Path

        from streampulse.config import data_dir
        from streampulse.extract import extract_table
        from streampulse.stage import run_tag_from

        run_tag = run_tag_from(get_current_context()["run_id"])
        wm_from = datetime.fromisoformat(Variable.get(watermark_key(table), default_var=EPOCH))
        result = extract_table(table, wm_from, datetime.fromisoformat(window_end),
                               Path(data_dir()) / run_tag / table)
        return {**result, "window_end": window_end, "run_tag": run_tag}

    @task
    def stage_to_s3(batch: dict) -> dict:
        from streampulse.stage import upload_files

        keys = upload_files(batch["table"], batch["files"], batch["run_tag"],
                            datetime.fromisoformat(batch["window_end"]))
        return {"table": batch["table"], "keys": keys, "window_end": batch["window_end"]}

    @task
    def load_to_snowflake(batch: dict) -> dict:
        from pathlib import Path

        from streampulse.config import data_dir
        from streampulse.load import copy_into_raw
        from streampulse.stage import run_tag_from

        work_dir = Path(data_dir()) / "load" / run_tag_from(get_current_context()["run_id"]) / batch["table"]
        rows = copy_into_raw(batch["table"], batch["keys"], work_dir)
        # Only now is it safe to move the watermark forward
        Variable.set(watermark_key(batch["table"]), batch["window_end"])
        return {"table": batch["table"], "rows_loaded": rows}

    window_end = open_window()
    extracted = extract.partial(window_end=window_end).expand(table=TABLE_NAMES)
    staged = stage_to_s3.expand(batch=extracted)
    loaded = load_to_snowflake.expand(batch=staged)

    dbt_run = BashOperator(task_id="dbt_run", bash_command=f"{DBT} deps --quiet && {DBT} run")
    dbt_test = BashOperator(task_id="dbt_test", bash_command=f"{DBT} test")

    loaded >> dbt_run >> dbt_test


streampulse_elt()
