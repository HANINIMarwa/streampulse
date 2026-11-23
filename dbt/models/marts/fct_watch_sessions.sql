{{
    config(
        materialized = 'incremental',
        unique_key = 'session_id',
        incremental_strategy = 'merge',
        cluster_by = ['session_date']
    )
}}

-- Incremental: only rebuild sessions that received events in the latest loads.
-- The 3-hour lookback re-merges sessions still in progress during the previous run.
with sessions as (
    select * from {{ ref('int_watch_sessions') }}
    {% if is_incremental() %}
    where session_id in (
        select session_id
        from {{ ref('stg_watch_events') }}
        where _loaded_at > (select dateadd(hour, -3, max(_last_loaded_at)) from {{ this }})
    )
    {% endif %}
)

select
    s.session_id,
    s.user_id,
    s.content_id,
    s.device,
    s.country_code,
    s.session_started_at,
    s.session_started_at::date                                   as session_date,
    s.session_last_event_at,
    s.watched_sec,
    round(s.watched_sec / 60, 2)                                 as watch_minutes,
    least(s.watched_sec / nullif(c.duration_sec, 0), 1)          as completion_ratio,
    s.is_completed,
    s.is_closed,
    s.event_count,
    s.pause_count,
    s.total_buffering_ms,
    s.avg_bitrate_kbps,
    s._last_loaded_at
from sessions s
left join {{ ref('stg_content') }} c using (content_id)
