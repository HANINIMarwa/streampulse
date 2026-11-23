select
    content_id,
    title,
    content_type,
    genre,
    release_year,
    duration_min,
    language,
    is_original
from {{ ref('stg_content') }}
