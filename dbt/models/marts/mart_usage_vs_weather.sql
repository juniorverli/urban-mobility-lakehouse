-- Grain: one row per city and UTC hour of a covered day. Usage next to ERA5 weather, ready for BI.
--
-- trips_started            measured trips (measurement 'trips') or the availability-based
--                          estimate (Dublin), summed over the city's active stations.
-- trips_per_station        trips_started divided by the stations that existed in that hour.
-- usage_index              trips_per_station divided by the same city's average for dry hours at the
--                          same local hour, weekday/weekend type and calendar month, so growth
--                          between months and years does not read as a weather effect. 1.0 means
--                          "as on a dry day", 0.7 means 30 percent lower. Null when there is no dry
--                          baseline for that combination.
-- season                   meteorological season, flipped for the southern hemisphere.
with activity as (

    select
        city,
        measurement,
        hour_utc,
        count(*) as active_stations,
        sum(trips_started) as trips_started,
        sum(trips_ended) as trips_ended,
        sum(minutes_ridden) as minutes_ridden,
        sum(member_trips_started) as member_trips_started,
        sum(casual_trips_started) as casual_trips_started,
        avg(avg_occupancy) as avg_occupancy
    from {{ ref('fct_station_activity_hourly') }}
    group by 1, 2, 3

),

joined as (

    select
        a.city,
        a.measurement,
        a.hour_utc,
        w.hour_local,
        w.local_hour,
        w.local_date,
        w.local_year,
        w.local_month,
        w.season,
        w.is_weekend,
        a.active_stations,
        a.trips_started,
        a.trips_ended,
        a.minutes_ridden,
        a.member_trips_started,
        a.casual_trips_started,
        a.avg_occupancy,
        cast(a.trips_started as double) / a.active_stations as trips_per_station,
        w.temperature_c,
        w.precipitation_mm,
        w.wind_speed_kmh,
        w.snowfall_cm,
        coalesce(w.precipitation_category, 'unknown') as precipitation_category,
        coalesce(w.temperature_band, 'unknown') as temperature_band,
        coalesce(w.wind_band, 'unknown') as wind_band,
        w.hour_utc is not null as has_weather
    from activity as a
    left join {{ ref('fct_weather_hourly') }} as w
        on a.city = w.city and a.hour_utc = w.hour_utc

),

with_baseline as (

    select
        *,
        avg(case when precipitation_category = 'none' then trips_per_station end) over (
            partition by city, local_year, local_month, local_hour, is_weekend
        ) as dry_baseline_per_station
    from joined

)

select
    city,
    measurement,
    hour_utc,
    hour_local,
    local_hour,
    local_date,
    local_year,
    local_month,
    season,
    is_weekend,
    active_stations,
    trips_started,
    trips_ended,
    minutes_ridden,
    member_trips_started,
    casual_trips_started,
    trips_per_station,
    avg_occupancy,
    temperature_c,
    precipitation_mm,
    wind_speed_kmh,
    snowfall_cm,
    precipitation_category,
    temperature_band,
    wind_band,
    has_weather,
    dry_baseline_per_station,
    trips_per_station / nullif(dry_baseline_per_station, 0) as usage_index
from with_baseline
