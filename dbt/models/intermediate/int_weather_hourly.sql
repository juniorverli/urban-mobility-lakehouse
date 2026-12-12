-- City-agnostic weather: one row per city and UTC hour, each column taken from the best-priority
-- source that has a value (see seeds/weather_source_priority.csv). Station observations win; a
-- reanalysis source fills what the station does not report (for example ECCC precipitation).
with ranked as (

    select
        w.*,
        coalesce(p.priority, 99) as priority
    from {{ ref('stg_weather_hourly') }} as w
    left join {{ ref('weather_source_priority') }} as p
        on w.city = p.city and w.source = p.source

)

select
    city,
    observed_at_utc as hour_utc,
    max_by(temperature_c, -priority) filter (where temperature_c is not null) as temperature_c,
    max_by(precipitation_mm, -priority) filter (where precipitation_mm is not null) as precipitation_mm,
    max_by(wind_speed_kmh, -priority) filter (where wind_speed_kmh is not null) as wind_speed_kmh,
    max_by(wind_direction_deg, -priority) filter (where wind_direction_deg is not null) as wind_direction_deg,
    max_by(snowfall_cm, -priority) filter (where snowfall_cm is not null) as snowfall_cm,
    max_by(humidity_pct, -priority) filter (where humidity_pct is not null) as humidity_pct,
    max_by(pressure_hpa, -priority) filter (where pressure_hpa is not null) as pressure_hpa,
    max_by(condition, -priority) filter (where condition is not null) as condition,
    max_by(source, -priority) filter (where temperature_c is not null) as temperature_source,
    max_by(source, -priority) filter (where precipitation_mm is not null) as precipitation_source
from ranked
group by 1, 2
