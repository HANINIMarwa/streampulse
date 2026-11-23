-- User dimension for BI. Email and full name stay out of the marts (PII minimisation).
with activity as (
    select
        user_id,
        min(session_date)          as first_watch_date,
        max(session_date)          as last_watch_date,
        count(*)                   as lifetime_sessions,
        sum(watch_minutes) / 60    as lifetime_watch_hours
    from {{ ref('fct_watch_sessions') }}
    group by user_id
)

select
    u.user_id,
    u.country_code,
    u.current_plan,
    u.current_plan <> 'free'                                   as is_paying,
    u.signup_date,
    date_trunc('month', u.signup_date)                         as signup_cohort_month,
    u.birth_year,
    case
        when year(current_date) - u.birth_year < 25 then '18-24'
        when year(current_date) - u.birth_year < 35 then '25-34'
        when year(current_date) - u.birth_year < 45 then '35-44'
        when year(current_date) - u.birth_year < 55 then '45-54'
        else '55+'
    end                                                        as age_band,
    a.first_watch_date,
    a.last_watch_date,
    coalesce(a.lifetime_sessions, 0)                           as lifetime_sessions,
    coalesce(a.lifetime_watch_hours, 0)                        as lifetime_watch_hours,
    coalesce(a.last_watch_date >= dateadd(day, -30, current_date), false) as is_active_30d
from {{ ref('stg_users') }} u
left join activity a using (user_id)
