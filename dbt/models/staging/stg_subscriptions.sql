select
    subscription_id,
    user_id,
    plan,
    monthly_price,
    status,
    start_date,
    end_date,
    status = 'active'             as is_active,
    updated_at
from {{ source('raw', 'subscriptions') }}
qualify row_number() over (partition by subscription_id order by updated_at desc, _loaded_at desc) = 1
