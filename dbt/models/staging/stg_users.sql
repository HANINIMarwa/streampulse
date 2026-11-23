-- One row per user: the latest version extracted from the source (RAW keeps every version)
select
    user_id,
    lower(email)                  as email,
    full_name,
    upper(country)                as country_code,
    birth_year,
    plan                          as current_plan,
    signup_ts                     as signed_up_at,
    signup_ts::date               as signup_date,
    updated_at
from {{ source('raw', 'users') }}
qualify row_number() over (partition by user_id order by updated_at desc, _loaded_at desc) = 1
