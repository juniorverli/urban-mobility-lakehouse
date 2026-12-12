-- Grain: one row per city and UTC hour of a covered day. Usage next to weather, ready for BI.
--
-- bikes_taken_per_station  usage proxy: bikes taken (availability drops) per active station.
-- usage_index              that rate divided by the same city's average for dry hours at the same
--                          local hour of day and weekday/weekend type; 1.0 means "as on a dry day",
--                          0.7 means 30 percent lower. Null when there is no dry baseline.
with activity as (

    select
        city,
        hour_utc,
        count(*) as active_stations,
        sum(bikes_taken) as bikes_taken,
        sum(bikes_returned) as bikes_returned,
        avg(avg_occupancy) as avg_occupancy
    from {{ ref('fct_station_activity_hourly') }}
    group by 1, 2

),

joined as (

    select
        a.city,
        a.hour_utc,
        w.hour_local,
        w.local_hour,
        w.local_date,
        w.is_weekend,
        a.active_stations,
        a.bikes_taken,
        a.bikes_returned,
        a.avg_occupancy,
        cast(a.bikes_taken as double) / a.active_stations as bikes_taken_per_station,
        w.temperature_c,
        w.precipitation_mm,
        w.wind_speed_kmh,
        w.snowfall_cm,
        w.condition,
        coalesce(w.precipitation_category, 'unknown') as precipitation_category,
        coalesce(w.temperature_band, 'unknown') as temperature_band,
        coalesce(w.wind_band, 'unknown') as wind_band,
        w.precipitation_source,
        w.hour_utc is not null as has_weather
    from activity as a
    left join {{ ref('fct_weather_hourly') }} as w
        on a.city = w.city and a.hour_utc = w.hour_utc

),

with_baseline as (

    select
        *,
        avg(case when precipitation_category = 'none' then bikes_taken_per_station end) over (
            partition by city, local_hour, is_weekend
        ) as dry_baseline_per_station
    from joined

)

select
    city,
    hour_utc,
    hour_local,
    local_hour,
    local_date,
    is_weekend,
    active_stations,
    bikes_taken,
    bikes_returned,
    bikes_taken_per_station,
    avg_occupancy,
    temperature_c,
    precipitation_mm,
    wind_speed_kmh,
    snowfall_cm,
    condition,
    precipitation_category,
    temperature_band,
    wind_band,
    precipitation_source,
    has_weather,
    dry_baseline_per_station,
    bikes_taken_per_station / nullif(dry_baseline_per_station, 0) as usage_index
from with_baseline
