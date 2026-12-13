-- Grain: one row per station and UTC hour, for every hour of every covered city-day in which the
-- station existed (between its first and last activity). Hours without activity are zero.
--
-- trips_started and trips_ended are MEASURED counts of trips when `measurement` is 'trips'. When it
-- is 'estimated_from_availability' (Dublin) they are the drops and rises in the number of bikes at
-- the station between snapshots, an estimate that nets out rides inside a snapshot interval.
-- minutes_ridden and the member/casual split exist only for measured trips. avg_bikes_available and
-- avg_occupancy exist only for cities with availability snapshots.
with hours as (

    select
        d.city,
        date_add('hour', h.hour_of_day, cast(d.covered_date as timestamp(6))) as hour_utc
    from {{ ref('int_covered_city_days') }} as d
    cross join unnest(sequence(0, 23)) as h(hour_of_day)

),

spine as (

    select
        s.station_key,
        s.city,
        c.measurement,
        s.station_id,
        s.capacity,
        hrs.hour_utc
    from {{ ref('dim_station') }} as s
    inner join {{ ref('dim_city') }} as c
        on s.city = c.city
    inner join hours as hrs
        on s.city = hrs.city
       and hrs.hour_utc >= date_trunc('hour', s.first_seen_utc)
       and hrs.hour_utc <= date_trunc('hour', s.last_seen_utc)

)

select
    spine.station_key,
    spine.city,
    spine.station_id,
    spine.hour_utc,
    spine.measurement,
    case
        when spine.measurement = 'trips' then coalesce(t.trips_started, 0)
        else coalesce(a.bikes_taken, 0)
    end as trips_started,
    case
        when spine.measurement = 'trips' then coalesce(t.trips_ended, 0)
        else coalesce(a.bikes_returned, 0)
    end as trips_ended,
    case
        when spine.measurement = 'trips' then coalesce(t.trips_ended, 0) - coalesce(t.trips_started, 0)
        else coalesce(a.bikes_returned, 0) - coalesce(a.bikes_taken, 0)
    end as net_flow,
    case when spine.measurement = 'trips' then coalesce(t.minutes_ridden, 0) end as minutes_ridden,
    case when spine.measurement = 'trips' then coalesce(t.member_trips_started, 0) end
        as member_trips_started,
    case when spine.measurement = 'trips' then coalesce(t.casual_trips_started, 0) end
        as casual_trips_started,
    coalesce(a.snapshots, 0) as snapshots,
    a.avg_bikes_available,
    spine.capacity,
    case
        when spine.capacity > 0 and a.avg_bikes_available is not null
            then a.avg_bikes_available / spine.capacity
    end as avg_occupancy
from spine
left join {{ ref('int_station_activity_hourly') }} as a
    on spine.city = a.city
   and spine.station_id = a.station_id
   and spine.hour_utc = a.hour_utc
left join {{ ref('int_trip_hourly') }} as t
    on spine.city = t.city
   and spine.station_id = t.station_id
   and spine.hour_utc = t.hour_utc
