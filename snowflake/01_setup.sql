-- =====================================================================
-- StreamPulse — one-time Snowflake setup
-- Run in a Snowflake worksheet as ACCOUNTADMIN.
-- Replace the 3 placeholders: <PUBLIC_KEY>, <YOUR_SNOWFLAKE_LOGIN>, and the S3 values in section 4.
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

-- 4. External stage pointing at the S3 data lake (uses the IAM user from infra/aws)
--    Keep these keys out of Git: paste them here in the worksheet only.
USE ROLE STREAMPULSE_ROLE;
USE DATABASE STREAMPULSE;
USE SCHEMA RAW;
CREATE STAGE IF NOT EXISTS S3_RAW_STAGE
  URL = 's3://<S3_BUCKET>/raw/'
  CREDENTIALS = (AWS_KEY_ID = '<AWS_ACCESS_KEY_ID>' AWS_SECRET_KEY = '<AWS_SECRET_ACCESS_KEY>')
  FILE_FORMAT = (TYPE = PARQUET USE_LOGICAL_TYPE = TRUE);

-- Check: should list the Parquet files once the first DAG run has staged them
-- LIST @S3_RAW_STAGE;
