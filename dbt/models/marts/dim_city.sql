select
    city,
    city_name,
    country,
    timezone,
    wave
from {{ ref('city') }}
