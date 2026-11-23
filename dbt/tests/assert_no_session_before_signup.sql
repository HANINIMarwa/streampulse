-- A user cannot watch before signing up (catches bad joins or broken source data)
select s.session_id, s.user_id, s.session_started_at, u.signed_up_at
from {{ ref('fct_watch_sessions') }} s
join {{ ref('stg_users') }} u using (user_id)
where s.session_started_at < u.signed_up_at
