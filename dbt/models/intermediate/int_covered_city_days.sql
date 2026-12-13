-- A city-day is covered when its usage source delivered enough data to be analysed AND weather
-- exists for it. Live availability feeds are event driven, so quiet hours have no rows; coverage is
-- therefore judged per day and the fact table zero-fills the quiet hours of a covered day.
-- Weather is only loaded for the analysis window, so this also keeps the window: snapshots polled
-- after it are not covered.
with weather_days as (

    select
        city,
        date(observed_at_utc) as covered_date
    from {{ ref('stg_weather_hourly') }}
    where temperature_c is not null
    group by 1, 2
    having count(*) >= {{ var('min_weather_hours_per_covered_day') }}

),

usage_days as (

    select
        city,
        date(reported_at_utc) as covered_date,
        count(*) as events
    from {{ ref('int_station_status_deduped') }}
    group by 1, 2
    having count(*) >= {{ var('min_snapshots_per_covered_day') }}

    union all

    select
        city,
        date(started_at_utc) as covered_date,
        count(*) as events
    from {{ ref('stg_trip') }}
    group by 1, 2
    having count(*) >= {{ var('min_trips_per_covered_day') }}

)

select
    u.city,
    u.covered_date,
    u.events
from usage_days as u
inner join weather_days as w
    on u.city = w.city
   and u.covered_date = w.covered_date
