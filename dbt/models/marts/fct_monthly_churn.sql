-- Monthly subscriber churn: cancellations / subscribers active on the 1st of the month
with subs as (
    select * from {{ ref('stg_subscriptions') }}
),

months as (
    select distinct date_trunc('month', session_date) as month_start
    from {{ ref('fct_watch_sessions') }}
)

select
    m.month_start,
    count_if(s.start_date < m.month_start
             and (s.end_date is null or s.end_date >= m.month_start))         as subscribers_at_start,
    count_if(s.end_date >= m.month_start
             and s.end_date < dateadd(month, 1, m.month_start))               as cancellations,
    count_if(s.start_date >= m.month_start
             and s.start_date < dateadd(month, 1, m.month_start))             as new_subscriptions,
    round(cancellations / nullif(subscribers_at_start, 0), 4)                as churn_rate
from months m
cross join subs s
group by m.month_start
