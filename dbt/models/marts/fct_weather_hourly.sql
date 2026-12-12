-- Grain: one row per city and UTC hour. Adds local time and simple weather bands.
-- precipitation_category follows common rain-rate classes (mm per hour): light below 2.5,
-- moderate below 7.6, heavy from 7.6. 'unknown' means no source had a value for the hour.
select
    w.city,
    w.hour_utc,
    {{ to_local('w.hour_utc', 'c.timezone') }} as hour_local,
    hour({{ to_local('w.hour_utc', 'c.timezone') }}) as local_hour,
    date({{ to_local('w.hour_utc', 'c.timezone') }}) as local_date,
    day_of_week({{ to_local('w.hour_utc', 'c.timezone') }}) in (6, 7) as is_weekend,
    w.temperature_c,
    w.precipitation_mm,
    w.wind_speed_kmh,
    w.wind_direction_deg,
    w.snowfall_cm,
    w.humidity_pct,
    w.pressure_hpa,
    w.condition,
    w.temperature_source,
    w.precipitation_source,
    case
        when w.precipitation_mm is null then 'unknown'
        when w.precipitation_mm = 0 then 'none'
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
from {{ ref('int_weather_hourly') }} as w
inner join {{ ref('dim_city') }} as c
    on w.city = c.city
