select
    city,
    city_name,
    country,
    timezone,
    hemisphere,
    measurement,
    wave
from {{ ref('city') }}
