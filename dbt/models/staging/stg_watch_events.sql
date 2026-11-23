-- Events are immutable, but a file can be re-extracted after a failure: dedupe on event_id
select
    event_id,
    session_id,
    user_id,
    content_id,
    event_type,
    event_ts                      as event_at,
    event_ts::date                as event_date,
    position_sec,
    device,
    upper(country)                as country_code,
    bitrate_kbps,
    buffering_ms,
    _loaded_at
from {{ source('raw', 'watch_events') }}
qualify row_number() over (partition by event_id order by _loaded_at desc) = 1
