-- Grain: one row per city and UTC hour. ERA5 reanalysis from Open-Meteo for every city, so
-- precipitation is MODELLED (0.25 degree grid), not gauged. Adds local time, the hemisphere-aware
-- meteorological season and simple weather bands.
--
-- precipitation_category: 'none' below `dry_threshold_mm` (ERA5 reports trace rain in many hours),
-- light below 2.5 mm per hour, moderate below 7.6, heavy from 7.6. 'unknown' means no value.
with local_time as (

    select
        w.*,
        c.hemisphere,
        {{ to_local('w.observed_at_utc', 'c.timezone') }} as hour_local
    from {{ ref('stg_weather_hourly') }} as w
    inner join {{ ref('dim_city') }} as c
        on w.city = c.city

)

select
    w.city,
    w.observed_at_utc as hour_utc,
    w.hour_local,
    hour(w.hour_local) as local_hour,
    date(w.hour_local) as local_date,
    year(w.hour_local) as local_year,
    month(w.hour_local) as local_month,
    {{ season('month(w.hour_local)', 'w.hemisphere') }} as season,
    day_of_week(w.hour_local) in (6, 7) as is_weekend,
    w.temperature_c,
    w.precipitation_mm,
    w.wind_speed_kmh,
    w.wind_direction_deg,
    w.snowfall_cm,
    w.humidity_pct,
    w.pressure_hpa,
    w.source as weather_source,
    case
        when w.precipitation_mm is null then 'unknown'
        when w.precipitation_mm < {{ var('dry_threshold_mm') }} then 'none'
        when w.precipitation_mm < 2.5 then 'light'
        when w.precipitation_mm < 7.6 then 'moderate'
        else 'heavy'
    end as precipitation_category,
    case
        when w.temperature_c is null then 'unknown'
        when w.temperature_c <= 0 then 'freezing'
        when w.temperature_c < 8 then 'cold'
        when w.temperature_c < 16 then 'mild'
        when w.temperature_c < 24 then 'warm'
        else 'hot'
    end as temperature_band,
    case
        when w.wind_speed_kmh is null then 'unknown'
        when w.wind_speed_kmh < 12 then 'calm'
        when w.wind_speed_kmh < 29 then 'breezy'
        else 'windy'
    end as wind_band
from local_time as w
