-- Trips started in the station-hour fact must equal the raw trips on covered days that have a start
-- station. Any difference is a trip lost or counted twice between staging and the fact table.
with raw as (

    select
        t.city,
        count(*) as raw_trips
    from {{ ref('stg_trip') }} as t
    inner join {{ ref('int_covered_city_days') }} as d
        on t.city = d.city
       and date(t.started_at_utc) = d.covered_date
    where t.start_station_id is not null
    group by 1

),

fact as (

    select city, sum(trips_started) as fact_trips
    from {{ ref('fct_station_activity_hourly') }}
    where measurement = 'trips'
    group by 1

)

select
    raw.city,
    raw.raw_trips,
    fact.fact_trips
from raw
left join fact on raw.city = fact.city
where fact.fact_trips is null
   or fact.fact_trips <> raw.raw_trips
