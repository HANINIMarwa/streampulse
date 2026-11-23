FROM apache/airflow:2.10.5-python3.11

USER airflow

# Python libraries used by the pipeline, pinned by Airflow's official constraints
COPY requirements.txt /requirements.txt
RUN pip install --no-cache-dir "apache-airflow==${AIRFLOW_VERSION}" -r /requirements.txt \
    --constraint "https://raw.githubusercontent.com/apache/airflow/constraints-2.10.5/constraints-3.11.txt"

# dbt lives in its own virtualenv so its dependencies never clash with Airflow's
RUN python -m venv /home/airflow/dbt_venv \
    && /home/airflow/dbt_venv/bin/pip install --no-cache-dir "dbt-core~=1.12.0" "dbt-snowflake~=1.12.0"

# Local scratch space for Parquet files between the extract and S3 upload tasks
RUN mkdir -p /opt/airflow/data
