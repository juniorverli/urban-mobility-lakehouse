select
    city,
    source,
    weather_station_id,
    {{ to_utc('observed_at') }} as observed_at_utc,
    temperature_c,
    precipitation_mm,
    wind_speed_kmh,
    wind_direction_deg,
    snowfall_cm,
    humidity_pct,
    pressure_hpa,
    condition
from {{ source('bronze', 'weather_hourly') }}
where observed_at is not null
