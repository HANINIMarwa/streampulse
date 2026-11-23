-- Handy queries to inspect the pipeline after a run (role STREAMPULSE_ROLE)
USE ROLE STREAMPULSE_ROLE;
USE WAREHOUSE STREAMPULSE_WH;
USE DATABASE STREAMPULSE;

-- Rows per RAW table and last load time
SELECT 'users' AS tbl, COUNT(*) AS rows_, MAX(_loaded_at) AS last_load FROM RAW.USERS
UNION ALL SELECT 'content', COUNT(*), MAX(_loaded_at) FROM RAW.CONTENT
UNION ALL SELECT 'subscriptions', COUNT(*), MAX(_loaded_at) FROM RAW.SUBSCRIPTIONS
UNION ALL SELECT 'watch_events', COUNT(*), MAX(_loaded_at) FROM RAW.WATCH_EVENTS;

-- Load history (which files were loaded, and how many rows)
SELECT file_name, row_count, status, last_load_time
FROM TABLE(INFORMATION_SCHEMA.COPY_HISTORY(TABLE_NAME => 'RAW.WATCH_EVENTS',
                                           START_TIME => DATEADD(day, -1, CURRENT_TIMESTAMP())))
ORDER BY last_load_time DESC;

-- Latest KPIs
SELECT * FROM MARTS.FCT_DAILY_KPIS ORDER BY kpi_date DESC LIMIT 14;
