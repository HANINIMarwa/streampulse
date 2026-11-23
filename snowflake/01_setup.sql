-- =====================================================================
-- StreamPulse — one-time Snowflake setup
-- Run in a Snowflake worksheet as ACCOUNTADMIN.
-- Replace the 2 placeholders: <PUBLIC_KEY> and <YOUR_SNOWFLAKE_LOGIN>.
-- =====================================================================
USE ROLE ACCOUNTADMIN;

-- 1. Role + compute (XSMALL, auto-suspends after 60 s to save credits)
CREATE ROLE IF NOT EXISTS STREAMPULSE_ROLE;
CREATE WAREHOUSE IF NOT EXISTS STREAMPULSE_WH
  WAREHOUSE_SIZE = XSMALL AUTO_SUSPEND = 60 AUTO_RESUME = TRUE INITIALLY_SUSPENDED = TRUE;
GRANT USAGE, OPERATE ON WAREHOUSE STREAMPULSE_WH TO ROLE STREAMPULSE_ROLE;

-- 2. Database: RAW is filled by Airflow; dbt creates STAGING, INTERMEDIATE and MARTS
CREATE DATABASE IF NOT EXISTS STREAMPULSE;
CREATE SCHEMA IF NOT EXISTS STREAMPULSE.RAW;
GRANT USAGE, CREATE SCHEMA ON DATABASE STREAMPULSE TO ROLE STREAMPULSE_ROLE;
GRANT ALL ON SCHEMA STREAMPULSE.RAW TO ROLE STREAMPULSE_ROLE;

-- 3. Service user for Airflow + dbt (key-pair auth, no password)
--    <PUBLIC_KEY> = output of `python scripts/generate_snowflake_keypair.py`
CREATE USER IF NOT EXISTS STREAMPULSE_SVC
  TYPE = SERVICE
  DEFAULT_ROLE = STREAMPULSE_ROLE
  DEFAULT_WAREHOUSE = STREAMPULSE_WH
  RSA_PUBLIC_KEY = '<PUBLIC_KEY>';
GRANT ROLE STREAMPULSE_ROLE TO USER STREAMPULSE_SVC;

-- Your own login also gets the role (to explore data and connect Power BI)
GRANT ROLE STREAMPULSE_ROLE TO USER <YOUR_SNOWFLAKE_LOGIN>;

-- 4. Internal landing stage: Airflow PUTs the lake's Parquet files here, then COPYs them
--    into RAW tables (files are purged after a successful load).
USE ROLE STREAMPULSE_ROLE;
USE DATABASE STREAMPULSE;
USE SCHEMA RAW;
CREATE STAGE IF NOT EXISTS LANDING_STAGE
  FILE_FORMAT = (TYPE = PARQUET USE_LOGICAL_TYPE = TRUE);
