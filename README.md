# StreamPulse — Modern Data Stack ELT Pipeline

![CI](https://github.com/HANINIMarwa/streampulse/actions/workflows/ci.yml/badge.svg)

End-to-end ELT pipeline for a fictional **video-streaming platform**: millions of player events flow from
the application database to a cloud data warehouse, are modelled with dbt, and feed a Power BI dashboard.

**Stack:** PostgreSQL · Apache Airflow · S3-compatible data lake (SeaweedFS, swappable for AWS S3) · Snowflake · dbt · Power BI · Docker · GitHub Actions

```mermaid
flowchart LR
    A[(PostgreSQL<br/>source app DB)] -->|1. extract<br/>incremental, Parquet| B[Airflow]
    B -->|2. stage| C[(S3 data lake<br/>SeaweedFS / AWS S3)]
    C -->|3. PUT + COPY INTO| D[(Snowflake<br/>RAW)]
    D -->|4. dbt run| E[(STAGING → MARTS)]
    E -->|5. dbt test| E
    E --> F[Power BI<br/>dashboard]
    S[Simulator DAG] -. new events every 15 min .-> A
```

## The five stages

| # | Stage | Tool | What happens |
| --- | --- | --- | --- |
| 1 | **Extract** | Airflow + Python | New/changed rows (`updated_at` > watermark) are streamed from PostgreSQL with a server-side cursor and written as Parquet, one mapped task per table. |
| 2 | **Stage** | S3 API (boto3) | Parquet files land in `s3://<bucket>/raw/<table>/load_date=YYYY-MM-DD/` — an immutable, replayable history. Runs on a local SeaweedFS container by default; point `S3_ENDPOINT_URL` at AWS to use real S3. |
| 3 | **Load** | Snowflake | Files are `PUT` into an internal stage, then `COPY INTO` append-only `RAW` tables with lineage columns (`_source_file`, `_loaded_at`). The watermark moves forward only after a successful load. |
| 4 | **Transform** | dbt | `staging` (clean + dedupe) → `intermediate` (events → sessions) → `marts` (star schema + KPI tables). The session fact table is incremental (merge). |
| 5 | **Test** | dbt | 34 data-quality tests: keys, accepted values, relationships, value ranges, and business rules (no viewing before sign-up, DAU ≤ MAU). |

## Data model

Source tables: `users`, `content`, `subscriptions`, `watch_events` (play, pause, resume, stop, complete).

| dbt layer | Models |
| --- | --- |
| staging | `stg_users`, `stg_content`, `stg_subscriptions`, `stg_watch_events` |
| intermediate | `int_watch_sessions` |
| marts | `fct_watch_sessions`, `dim_users`, `dim_content`, `fct_daily_kpis`, `fct_monthly_churn`, `fct_content_performance` |

**KPIs (12):** DAU, 30-day MAU, stickiness (DAU/MAU), sessions, watch hours, average session length,
completion rate, rebuffering rate, average buffering time, new sign-ups, paid subscribers & MRR, monthly churn rate.

## Run it

**Prerequisites:** Docker Desktop, Python 3.10+, a Snowflake account (the 30-day trial needs no credit card).
No AWS account needed: the data lake runs locally.

```bash
# 1. Configuration
cp .env.example .env                           # then fill in the values
python scripts/generate_snowflake_keypair.py   # writes secrets/rsa_key.p8, prints the public key

# 2. Snowflake: run snowflake/01_setup.sql in a worksheet (paste the public key)

# 3. Start the source DB, the data lake and Airflow
docker compose up -d --build                   # Airflow UI on http://localhost:8080

# 4. Seed the source DB: 50k users, 3k titles, ~2M watch events over 90 days
docker compose exec airflow-scheduler python -m streampulse.generator backfill

# 5. In the Airflow UI: unpause `streampulse_elt` (and `streampulse_simulator` for live data)
```

**Using real AWS S3 instead of the local lake:** create a bucket and an IAM user with
[`infra/aws/iam_policy.json`](infra/aws/iam_policy.json), put its keys in `LAKE_ACCESS_KEY` / `LAKE_SECRET_KEY`,
and set `S3_ENDPOINT_URL` to an empty value in `docker-compose.yml`. No code change.

Then connect Power BI to the `MARTS` schema — see [`powerbi/README.md`](powerbi/README.md).

## Design decisions

- **ELT, not ETL** — raw data is loaded first and transformed inside Snowflake, where compute scales; the raw layer stays replayable.
- **Watermark committed after load** — a failed run never skips data; it is re-extracted on the next run.
- **Idempotent loads** — Snowflake tracks loaded files, and staging models dedupe on primary keys, so retries cannot duplicate rows.
- **Incremental session model** — only sessions touched by recent loads are recomputed (with a 3-hour lookback for in-progress sessions).
- **Storage-agnostic lake** — the pipeline talks the S3 API only, so the same code runs on SeaweedFS, MinIO or AWS S3.
- **Security** — Snowflake service user with key-pair auth (no password), least-privilege IAM policy for AWS, no secrets in Git, no PII in the marts.
- **Cost** — XSMALL warehouse with 60 s auto-suspend.

## Repository layout

```
dags/                Airflow DAGs (ELT pipeline + activity simulator)
streampulse/         Python package: generator, extract, stage (S3), load (Snowflake), shared schema
dbt/                 dbt project (staging, intermediate, marts, tests)
source/init/         PostgreSQL source schema
snowflake/           Snowflake setup and check queries
infra/aws/           IAM policy for the pipeline user
powerbi/             Dashboard guide and DAX measures
tests/               Unit tests (pytest)
docker/airflow/      Airflow image with dbt in its own virtualenv
```

## Local development

```bash
python -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
ruff check . && pytest
```
