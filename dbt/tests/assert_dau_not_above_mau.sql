-- Daily active users can never exceed the 30-day active users that include that day
select kpi_date, daily_active_users, monthly_active_users_30d
from {{ ref('fct_daily_kpis') }}
where daily_active_users > monthly_active_users_30d
