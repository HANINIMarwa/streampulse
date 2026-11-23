-- Per-title performance, for the "top content" page of the dashboard
select
    c.content_id,
    c.title,
    c.content_type,
    c.genre,
    c.is_original,
    count(*)                                         as sessions,
    count(distinct s.user_id)                        as unique_viewers,
    round(sum(s.watch_minutes) / 60, 1)              as watch_hours,
    round(avg(s.completion_ratio), 4)                as avg_completion_ratio,
    round(avg(iff(s.is_completed, 1, 0)), 4)         as completion_rate,
    rank() over (order by sum(s.watch_minutes) desc) as watch_time_rank
from {{ ref('fct_watch_sessions') }} s
join {{ ref('dim_content') }} c using (content_id)
group by c.content_id, c.title, c.content_type, c.genre, c.is_original
