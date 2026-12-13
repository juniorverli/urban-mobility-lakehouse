-- Grain: one row per UTC hour of a covered Dublin day. Dublin's ESTIMATED bike-share usage (drops in
-- station availability) next to the hourly count of cyclists on Dublin City Council's counters, so
-- the proxy can be checked against a measurement. The counters see every cyclist, bike share or not,
-- on a handful of routes; use the correlation, never the level. `counters_reporting` varies by hour
-- (counters fail and are replaced), so compare hours with the same count or normalise per counter.
select
    u.city,
    u.hour_utc,
    u.hour_local,
    u.local_hour,
    u.local_date,
    u.is_weekend,
    u.trips_started as estimated_trips_started,
    u.active_stations,
    c.cyclists_counted,
    c.counters_reporting,
    u.temperature_c,
    u.precipitation_mm
from {{ ref('mart_usage_vs_weather') }} as u
inner join (
    select
        city,
        hour_utc,
        sum(cyclists) as cyclists_counted,
        count(distinct site) as counters_reporting
    from {{ ref('fct_cycle_count_hourly') }}
    group by 1, 2
) as c
    on u.city = c.city and u.hour_utc = c.hour_utc
where u.measurement = 'estimated_from_availability'
