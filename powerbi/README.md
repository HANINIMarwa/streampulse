# Power BI dashboard

The dashboard reads the dbt **MARTS** schema in Snowflake. Build it in Power BI Desktop and
save it here as `StreamPulse.pbix` (plus a screenshot `dashboard.png` for the main README).

## 1. Connect

1. *Get data* → **Snowflake**.
2. Server: `<account_identifier>.snowflakecomputing.com` — Warehouse: `STREAMPULSE_WH`.
3. Sign in with **your own** Snowflake login (it has `STREAMPULSE_ROLE`; see `snowflake/01_setup.sql`).
4. Pick database `STREAMPULSE`, schema `MARTS`, and load:
   `FCT_DAILY_KPIS`, `FCT_WATCH_SESSIONS`, `DIM_USERS`, `DIM_CONTENT`, `FCT_CONTENT_PERFORMANCE`, `FCT_MONTHLY_CHURN`.
5. Mode: **Import** (fast, refresh on schedule) — DirectQuery also works but costs warehouse time per click.

## 2. Model (star schema)

| From | To | Cardinality |
| --- | --- | --- |
| `FCT_WATCH_SESSIONS[USER_ID]` | `DIM_USERS[USER_ID]` | many → one |
| `FCT_WATCH_SESSIONS[CONTENT_ID]` | `DIM_CONTENT[CONTENT_ID]` | many → one |
| `FCT_WATCH_SESSIONS[SESSION_DATE]` | `Date[Date]` | many → one |
| `FCT_DAILY_KPIS[KPI_DATE]` | `Date[Date]` | one → one |

Create the `Date` table with: `Date = CALENDARAUTO()` and mark it as a date table.

## 3. Measures (12 KPIs)

Paste the measures from [`measures.dax`](measures.dax).

## 4. Pages

| Page | Visuals |
| --- | --- |
| **Overview** | KPI cards: DAU, MAU, Stickiness, Watch hours, MRR, Paid subscribers · line: DAU and MAU over time · column: watch hours per day |
| **Engagement** | Avg session minutes, Completion rate · bar: sessions by device · matrix: hour of day × weekday (from `SESSION_STARTED_AT`) |
| **Content** | Table: top 20 titles by watch hours · donut: watch hours by genre · scatter: unique viewers vs completion rate |
| **Revenue & churn** | MRR trend · churn rate by month (`FCT_MONTHLY_CHURN`) · paying users by plan and country |
| **Quality of experience** | Rebuffering rate, Avg buffering seconds · bitrate by device |

Slicers on every page: date range, country, device, plan.
