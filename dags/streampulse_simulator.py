"""
### StreamPulse simulator

Plays the role of the live application: every 15 minutes it writes new watch events,
sign-ups and plan changes into the source PostgreSQL database.
Run the backfill once before enabling it (see README).
"""
from __future__ import annotations

import os
from datetime import timedelta

import pendulum
from airflow.decorators import dag, task


@dag(
    dag_id="streampulse_simulator",
    schedule="*/15 * * * *",
    start_date=pendulum.datetime(2026, 1, 1, tz="UTC"),
    catchup=False,
    max_active_runs=1,
    default_args={"owner": "streampulse", "retries": 1, "retry_delay": timedelta(minutes=1)},
    tags=["streampulse", "source"],
    doc_md=__doc__,
)
def streampulse_simulator():

    @task
    def simulate_activity() -> dict:
        from streampulse.generator import run_incremental

        return run_incremental(events=int(os.getenv("SIM_EVENTS_PER_RUN", "5000")), minutes=15)

    simulate_activity()


streampulse_simulator()
