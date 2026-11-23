-- Turn player events into viewing sessions (one row per session_id)
select
    session_id,
    any_value(user_id)                               as user_id,
    any_value(content_id)                            as content_id,
    any_value(device)                                as device,
    any_value(country_code)                          as country_code,
    min(event_at)                                    as session_started_at,
    max(event_at)                                    as session_last_event_at,
    max(position_sec)                                as watched_sec,
    count(*)                                         as event_count,
    count_if(event_type = 'pause')                   as pause_count,
    boolor_agg(event_type = 'complete')              as is_completed,
    boolor_agg(event_type in ('stop', 'complete'))   as is_closed,
    sum(buffering_ms)                                as total_buffering_ms,
    avg(bitrate_kbps)                                as avg_bitrate_kbps,
    max(_loaded_at)                                  as _last_loaded_at
from {{ ref('stg_watch_events') }}
group by session_id
