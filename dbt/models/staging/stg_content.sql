select
    content_id,
    title,
    content_type,
    genre,
    release_year,
    duration_sec,
    round(duration_sec / 60, 0)   as duration_min,
    language,
    is_original,
    updated_at
from {{ source('raw', 'content') }}
qualify row_number() over (partition by content_id order by updated_at desc, _loaded_at desc) = 1
