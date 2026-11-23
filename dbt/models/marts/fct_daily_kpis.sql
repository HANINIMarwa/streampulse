-- One row per day with the platform KPIs used by the Power BI dashboard
with sessions as (
    select * from {{ ref('fct_watch_sessions') }}
),

days as (
    select distinct session_date as kpi_date from sessions
),

engagement as (
    select
        session_date                                             as kpi_date,
        count(distinct user_id)                                  as daily_active_users,
        count(*)                                                 as sessions,
        sum(watch_minutes) / 60                                  as watch_hours,
        avg(watch_minutes)                                       as avg_session_minutes,
        avg(iff(is_completed, 1, 0))                             as completion_rate,
        avg(iff(total_buffering_ms > 2000, 1, 0))                as rebuffering_rate,
        avg(total_buffering_ms) / 1000                           as avg_buffering_sec
    from sessions
    group by session_date
),

monthly_active as (
    -- Rolling 30-day active users, for the DAU/MAU "stickiness" ratio
    select d.kpi_date, count(distinct s.user_id) as monthly_active_users_30d
    from days d
    join sessions s
      on s.session_date between dateadd(day, -29, d.kpi_date) and d.kpi_date
    group by d.kpi_date
),

signups as (
    select signup_date as kpi_date, count(*) as new_signups
    from {{ ref('stg_users') }}
    group by signup_date
),

subscribers as (
    select
        d.kpi_date,
        count(*)               as active_paid_subscribers,
        sum(s.monthly_price)   as mrr
    from days d
    join {{ ref('stg_subscriptions') }} s
      on s.start_date <= d.kpi_date
     and (s.end_date is null or s.end_date > d.kpi_date)
    group by d.kpi_date
),

cancellations as (
    select end_date as kpi_date, count(*) as cancellations
    from {{ ref('stg_subscriptions') }}
    where status = 'cancelled'
    group by end_date
)

select
    d.kpi_date,
    e.daily_active_users,
    m.monthly_active_users_30d,
    round(e.daily_active_users / nullif(m.monthly_active_users_30d, 0), 4)  as dau_mau_ratio,
    e.sessions,
    round(e.watch_hours, 1)                                                 as watch_hours,
    round(e.avg_session_minutes, 1)                                         as avg_session_minutes,
    round(e.completion_rate, 4)                                             as completion_rate,
    round(e.rebuffering_rate, 4)                                            as rebuffering_rate,
    round(e.avg_buffering_sec, 2)                                           as avg_buffering_sec,
    coalesce(su.new_signups, 0)                                             as new_signups,
    coalesce(sb.active_paid_subscribers, 0)                                 as active_paid_subscribers,
    coalesce(sb.mrr, 0)                                                     as mrr,
    coalesce(c.cancellations, 0)                                            as cancellations
from days d
left join engagement e      on e.kpi_date = d.kpi_date
left join monthly_active m  on m.kpi_date = d.kpi_date
left join signups su        on su.kpi_date = d.kpi_date
left join subscribers sb    on sb.kpi_date = d.kpi_date
left join cancellations c   on c.kpi_date = d.kpi_date
