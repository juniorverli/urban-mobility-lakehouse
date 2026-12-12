-- Grain: one row per station and UTC hour, for every hour of every covered city-day in which the
-- station existed (between its first and last snapshot). Hours without snapshots are zero activity.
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
        s.station_id,
        s.capacity,
        hrs.hour_utc
    from {{ ref('dim_station') }} as s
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
    coalesce(a.bikes_taken, 0) as bikes_taken,
    coalesce(a.bikes_returned, 0) as bikes_returned,
    coalesce(a.bikes_returned, 0) - coalesce(a.bikes_taken, 0) as net_flow,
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
